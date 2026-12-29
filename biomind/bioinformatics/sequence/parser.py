"""Simple DNA sequence reader and checker for plain text and FASTA format.

- Keeps the exact original text the user submitted.
- Removes spaces and line breaks, and converts DNA letters to uppercase.
- Allows A, C, G, T (and N as an unknown-letter placeholder when enabled).
- Computes a SHA-256 fingerprint of the cleaned DNA letters.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Literal

VALID_DNA_BASES = frozenset("ACGT")
VALID_DNA_BASES_WITH_N = frozenset("ACGTN")
_WHITESPACE_RE = re.compile(r"\s+")

SequenceFormat = Literal["raw", "fasta"]


class SequenceValidationError(ValueError):
    """Raised when a DNA sequence input is empty, badly formatted, or has invalid letters."""


@dataclass(frozen=True)
class ParsedSequence:
    """Cleaned and checked DNA sequence with its original text and fingerprint."""

    original_input: str
    sequence_format: SequenceFormat
    header: str | None
    normalized_sequence: str
    length: int
    checksum_sha256: str
    contains_unknown_bases: bool


def parse_dna_sequence(
    raw_input: str,
    *,
    sequence_format: Literal["raw", "fasta", "auto"] = "auto",
    allow_unknown_n: bool = True,
) -> ParsedSequence:
    """Parse and validate a single DNA sequence in plain text or FASTA format."""
    if not isinstance(raw_input, str):
        raise SequenceValidationError("DNA input must be text.")

    stripped = raw_input.strip()
    if not stripped:
        raise SequenceValidationError("DNA sequence cannot be empty.")

    if sequence_format not in {"raw", "fasta", "auto"}:
        raise SequenceValidationError(
            f"Unsupported sequence format {sequence_format!r}. Use 'raw', 'fasta', or 'auto'."
        )

    lines = [line.strip() for line in raw_input.splitlines() if line.strip()]
    first_line = lines[0]

    resolved_format: SequenceFormat
    if sequence_format == "auto":
        resolved_format = "fasta" if first_line.startswith(">") else "raw"
    else:
        resolved_format = sequence_format

    header: str | None = None
    if resolved_format == "fasta":
        if not first_line.startswith(">"):
            raise SequenceValidationError(
                "FASTA input must start with a '>' title line."
            )
        extra_headers = [line for line in lines[1:] if line.startswith(">")]
        if extra_headers:
            raise SequenceValidationError(
                "Only one DNA sequence is allowed per input (found more than one '>' title line)."
            )
        header_text = first_line[1:].strip()
        header = header_text if header_text else None
        body_text = "".join(lines[1:])
    else:
        if first_line.startswith(">"):
            raise SequenceValidationError(
                "Plain DNA input cannot start with '>'. Choose 'fasta' format for text with a title line."
            )
        if any(line.startswith(">") for line in lines[1:]):
            raise SequenceValidationError(
                "Plain DNA input cannot contain '>' title lines."
            )
        body_text = "".join(lines)

    normalized = _WHITESPACE_RE.sub("", body_text).upper()
    if not normalized:
        raise SequenceValidationError("DNA sequence contains no letters after cleaning.")

    allowed = VALID_DNA_BASES_WITH_N if allow_unknown_n else VALID_DNA_BASES
    invalid = sorted(set(normalized) - allowed)
    if invalid:
        allowed_label = "A, C, G, T, N" if allow_unknown_n else "A, C, G, T"
        raise SequenceValidationError(
            f"Invalid DNA character(s) found: {', '.join(repr(ch) for ch in invalid)}. "
            f"Only {allowed_label} are allowed."
        )

    checksum = hashlib.sha256(normalized.encode("ascii")).hexdigest()
    return ParsedSequence(
        original_input=raw_input,
        sequence_format=resolved_format,
        header=header,
        normalized_sequence=normalized,
        length=len(normalized),
        checksum_sha256=checksum,
        contains_unknown_bases=("N" in normalized),
    )


def parse_multi_fasta_sequences(
    raw_input: str,
    *,
    allow_unknown_n: bool = True,
    min_sequences: int = 2,
    max_sequences: int = 20,
) -> list[ParsedSequence]:
    """Parse a multi-FASTA block containing two or more DNA sequences.

    Each entry must start with a '>' header line. Keeps parse_dna_sequence()
    strictly single-sequence for non-comparison workflows.
    """
    if not isinstance(raw_input, str):
        raise SequenceValidationError("Multi-FASTA input must be text.")

    lines = [line.strip() for line in raw_input.splitlines() if line.strip()]
    if not lines:
        raise SequenceValidationError("Multi-FASTA input cannot be empty.")
    if not lines[0].startswith(">"):
        raise SequenceValidationError("Multi-FASTA input must start with a '>' header line.")

    blocks: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        if line.startswith(">"):
            if current:
                blocks.append(current)
            current = [line]
        else:
            current.append(line)
    if current:
        blocks.append(current)

    if len(blocks) < min_sequences:
        raise SequenceValidationError(
            f"Multi-FASTA input must contain at least {min_sequences} sequences (found {len(blocks)})."
        )
    if len(blocks) > max_sequences:
        raise SequenceValidationError(
            f"Multi-FASTA input supports at most {max_sequences} sequences (found {len(blocks)})."
        )

    parsed: list[ParsedSequence] = []
    for idx, block in enumerate(blocks, start=1):
        try:
            parsed.append(
                parse_dna_sequence(
                    "\n".join(block),
                    sequence_format="fasta",
                    allow_unknown_n=allow_unknown_n,
                )
            )
        except SequenceValidationError as error:
            raise SequenceValidationError(f"Sequence #{idx}: {error}") from error
    return parsed
