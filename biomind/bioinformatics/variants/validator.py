"""Simple format checks for genetic changes (variants).

This module checks only input format and simple letter consistency.
It does NOT look up genes, predict effects, or guess a missing genome map version.
Real database lookup and normalization happen later (Phase 3, Ensembl VEP).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_RSID_RE = re.compile(r"^rs[1-9][0-9]*$", re.IGNORECASE)
# Basic HGVS shape: <reference_name>:<letter_type>.<change>
# Example: NM_000546.6:c.743G>A or NC_000017.11:g.7674220C>T
_HGVS_RE = re.compile(r"^[A-Za-z0-9_.()-]+:[cgmnopr]\.[A-Za-z0-9_*+\-?>=\[\]()]+$")
_DNA_ALLELE_RE = re.compile(r"^[ACGT]+$")
_CONTIG_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


class VariantValidationError(ValueError):
    """Raised when a genetic change input is missing required details or badly formatted."""


@dataclass(frozen=True)
class ReferenceAlleleCheckResult:
    """Result of comparing a user's original DNA letter(s) against a reference snippet."""

    matches: bool
    position: int
    expected_ref_allele: str
    observed_ref_allele: str
    message: str


def normalize_rsid(value: str) -> str:
    """Check and clean a database variant ID such as 'rs12345'."""
    if not isinstance(value, str):
        raise VariantValidationError("rsID must be text.")
    cleaned = value.strip()
    if not _RSID_RE.match(cleaned):
        raise VariantValidationError(
            f"Invalid rsID {value!r}. Expected 'rs' followed by digits (for example, 'rs121912651')."
        )
    return f"rs{cleaned[2:]}"


def validate_hgvs_syntax(value: str) -> str:
    """Check that text follows basic HGVS change notation (syntax check only)."""
    if not isinstance(value, str):
        raise VariantValidationError("HGVS text must be a string.")
    cleaned = value.strip()
    if not cleaned:
        raise VariantValidationError("HGVS text cannot be empty.")
    if any(ch.isspace() for ch in cleaned):
        raise VariantValidationError("HGVS text cannot contain spaces.")
    if not _HGVS_RE.match(cleaned):
        raise VariantValidationError(
            f"Unsupported or invalid HGVS format {value!r}. "
            "Expected a reference name, ':', a prefix (c/g/m/n/o/p/r), '.', and the change "
            "(for example, 'NC_000017.11:g.7674220C>T')."
        )
    return cleaned


def validate_genome_assembly(value: str | None) -> str:
    """Require an explicit genome map version (never guess GRCh37 or GRCh38)."""
    if value is None or not isinstance(value, str):
        raise VariantValidationError(
            "Genome map version (genome_assembly) is required for map-position variants. "
            "BioMind never guesses GRCh37 or GRCh38."
        )
    cleaned = value.strip()
    if not cleaned:
        raise VariantValidationError(
            "Genome map version (genome_assembly) cannot be empty. "
            "Please state it clearly (for example, 'GRCh38' or 'GRCh37')."
        )
    return cleaned


def normalize_chromosome(value: str) -> str:
    """Clean a chromosome or region name (for example, 'chr17' -> '17', 'chrM' -> 'MT')."""
    if not isinstance(value, str):
        raise VariantValidationError("Chromosome name must be text.")
    cleaned = value.strip()
    if not cleaned:
        raise VariantValidationError("Chromosome name cannot be empty.")
    if not _CONTIG_RE.match(cleaned):
        raise VariantValidationError(
            f"Invalid chromosome or region name {value!r}."
        )
    if cleaned.lower().startswith("chr") and len(cleaned) > 3:
        cleaned = cleaned[3:]
    if cleaned.upper() in {"M", "MT"}:
        return "MT"
    if cleaned.upper() in {"X", "Y"}:
        return cleaned.upper()
    return cleaned


def validate_allele(value: str, *, label: str) -> str:
    """Check that a DNA letter string is non-empty and uses only A, C, G, or T."""
    if not isinstance(value, str):
        raise VariantValidationError(f"{label} must be text.")
    cleaned = value.strip().upper()
    if not cleaned:
        raise VariantValidationError(f"{label} cannot be empty.")
    if not _DNA_ALLELE_RE.match(cleaned):
        raise VariantValidationError(
            f"Invalid {label} {value!r}. Only A, C, G, and T are allowed."
        )
    return cleaned


def check_reference_allele_match(
    *,
    reference_window: str,
    window_start_position: int,
    variant_position: int,
    expected_ref_allele: str,
) -> ReferenceAlleleCheckResult:
    """Check if the user's original letter(s) match the reference DNA at the given position.

    Positions are 1-based (the first letter in the genome is position 1).
    """
    if window_start_position < 1:
        raise VariantValidationError("window_start_position must be 1 or greater.")
    if variant_position < 1:
        raise VariantValidationError("variant_position must be 1 or greater.")

    clean_ref = reference_window.strip().upper()
    if not clean_ref:
        raise VariantValidationError("Reference DNA snippet cannot be empty.")

    expected = validate_allele(expected_ref_allele, label="reference allele")

    start_idx = variant_position - window_start_position
    end_idx = start_idx + len(expected)
    if start_idx < 0 or end_idx > len(clean_ref):
        raise VariantValidationError(
            f"Position {variant_position} (length {len(expected)}) falls outside the "
            f"provided reference DNA snippet ({window_start_position}..{window_start_position + len(clean_ref) - 1})."
        )

    observed = clean_ref[start_idx:end_idx]
    matches = observed == expected
    if matches:
        message = (
            f"Original letter(s) '{expected}' match the reference DNA at position {variant_position}."
        )
    else:
        message = (
            f"Mismatch at position {variant_position}: user gave '{expected}', "
            f"but the reference DNA has '{observed}'."
        )

    return ReferenceAlleleCheckResult(
        matches=matches,
        position=variant_position,
        expected_ref_allele=expected,
        observed_ref_allele=observed,
        message=message,
    )
