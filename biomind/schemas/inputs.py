"""Pydantic v2 request schemas for BioMind's three input modes.

1. SequenceRequest  — plain DNA or FASTA text + research question
2. VariantRequest   — rsID, HGVS text, or genomic map position + research question
3. CombinedRequest  — both a DNA sequence and a variant together + research question

Safety rules:
- Never guess the species or genome map version (e.g., GRCh37 vs GRCh38).
- Never guess where an unanchored DNA snippet sits on the genome.
- Keep the original submitted DNA text and a SHA-256 fingerprint.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, field_validator, model_validator

from biomind.bioinformatics.sequence import parse_dna_sequence
from biomind.bioinformatics.variants import (
    check_reference_allele_match,
    normalize_chromosome,
    normalize_rsid,
    validate_allele,
    validate_genome_assembly,
    validate_hgvs_syntax,
)


def _clean_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


def _clean_required_text(value: str, *, label: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{label} cannot be empty.")
    return cleaned


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RsidVariant(_StrictModel):
    """Variant identified by a standard database ID (for example, 'rs121912651')."""

    representation: Literal["rsid"] = "rsid"
    rsid: str
    organism: str | None = None
    genome_assembly: str | None = None

    @field_validator("rsid")
    @classmethod
    def _check_rsid(cls, value: str) -> str:
        return normalize_rsid(value)

    @field_validator("organism", "genome_assembly")
    @classmethod
    def _check_optional(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class HgvsVariant(_StrictModel):
    """Variant written in standard HGVS text notation (syntax checked only)."""

    representation: Literal["hgvs"] = "hgvs"
    hgvs: str
    organism: str | None = None
    genome_assembly: str | None = None

    @field_validator("hgvs")
    @classmethod
    def _check_hgvs(cls, value: str) -> str:
        return validate_hgvs_syntax(value)

    @field_validator("organism", "genome_assembly")
    @classmethod
    def _check_optional(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)


class GenomicCoordinateVariant(_StrictModel):
    """Variant located by chromosome, 1-based position, original letter(s), and new letter(s)."""

    representation: Literal["genomic"] = "genomic"
    organism: str
    genome_assembly: str
    chromosome: str
    position: int = Field(ge=1)
    reference_allele: str
    alternate_allele: str

    @field_validator("organism")
    @classmethod
    def _check_organism(cls, value: str) -> str:
        return _clean_required_text(value, label="Organism (species)")

    @field_validator("genome_assembly")
    @classmethod
    def _check_assembly(cls, value: str) -> str:
        return validate_genome_assembly(value)

    @field_validator("chromosome")
    @classmethod
    def _check_chromosome(cls, value: str) -> str:
        return normalize_chromosome(value)

    @field_validator("reference_allele")
    @classmethod
    def _check_ref(cls, value: str) -> str:
        return validate_allele(value, label="reference allele")

    @field_validator("alternate_allele")
    @classmethod
    def _check_alt(cls, value: str) -> str:
        return validate_allele(value, label="alternate allele")

    @model_validator(mode="after")
    def _check_alleles_differ(self) -> GenomicCoordinateVariant:
        if self.reference_allele == self.alternate_allele:
            raise ValueError(
                "Original letter(s) and new letter(s) must be different."
            )
        return self


VariantInput = Annotated[
    RsidVariant | HgvsVariant | GenomicCoordinateVariant,
    Field(discriminator="representation"),
]


class SequencePayload(_StrictModel):
    """DNA sequence payload used inside a combined request."""

    sequence: str
    sequence_format: Literal["raw", "fasta", "auto"] = "raw"
    organism: str | None = None
    genome_assembly: str | None = None
    chromosome: str | None = None
    start_position: int | None = Field(default=None, ge=1)
    strand: Literal["+", "-"] | None = None

    # Filled automatically after checking the DNA text
    resolved_format: Literal["raw", "fasta"] | None = None
    fasta_header: str | None = None
    normalized_sequence: str | None = None
    sequence_length: int | None = None
    checksum_sha256: str | None = None
    contains_unknown_bases: bool | None = None
    is_coordinate_anchored: bool = False

    @field_validator("organism", "genome_assembly")
    @classmethod
    def _check_optional(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)

    @field_validator("chromosome")
    @classmethod
    def _check_chromosome(cls, value: str | None) -> str | None:
        cleaned = _clean_optional_text(value)
        if cleaned is None:
            return None
        return normalize_chromosome(cleaned)

    @model_validator(mode="after")
    def _parse_and_check(self) -> SequencePayload:
        parsed = parse_dna_sequence(
            self.sequence,
            sequence_format=self.sequence_format,
            allow_unknown_n=True,
        )
        self.resolved_format = parsed.sequence_format
        self.fasta_header = parsed.header
        self.normalized_sequence = parsed.normalized_sequence
        self.sequence_length = parsed.length
        self.checksum_sha256 = parsed.checksum_sha256
        self.contains_unknown_bases = parsed.contains_unknown_bases
        self.is_coordinate_anchored = all(
            item is not None
            for item in (
                self.organism,
                self.genome_assembly,
                self.chromosome,
                self.start_position,
                self.strand,
            )
        )
        return self


class SequenceRequest(_StrictModel):
    """Top-level request for DNA-sequence-only research."""

    input_type: Literal["sequence"] = "sequence"
    sequence: str
    sequence_format: Literal["raw", "fasta", "auto"] = "raw"
    organism: str | None = None
    genome_assembly: str | None = None
    research_question: str

    # Filled automatically after checking the DNA text
    resolved_format: Literal["raw", "fasta"] | None = None
    fasta_header: str | None = None
    normalized_sequence: str | None = None
    sequence_length: int | None = None
    checksum_sha256: str | None = None
    contains_unknown_bases: bool | None = None

    @field_validator("organism", "genome_assembly")
    @classmethod
    def _check_optional(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)

    @field_validator("research_question")
    @classmethod
    def _check_question(cls, value: str) -> str:
        return _clean_required_text(value, label="Research question")

    @model_validator(mode="after")
    def _parse_and_check(self) -> SequenceRequest:
        parsed = parse_dna_sequence(
            self.sequence,
            sequence_format=self.sequence_format,
            allow_unknown_n=True,
        )
        self.resolved_format = parsed.sequence_format
        self.fasta_header = parsed.header
        self.normalized_sequence = parsed.normalized_sequence
        self.sequence_length = parsed.length
        self.checksum_sha256 = parsed.checksum_sha256
        self.contains_unknown_bases = parsed.contains_unknown_bases
        return self


class VariantRequest(_StrictModel):
    """Top-level request for genetic-change-only research."""

    input_type: Literal["variant"] = "variant"
    variant: VariantInput
    research_question: str

    @field_validator("research_question")
    @classmethod
    def _check_question(cls, value: str) -> str:
        return _clean_required_text(value, label="Research question")


MappingStatus = Literal[
    "matched",
    "ref_mismatch",
    "outside_window",
    "unanchored",
    "unsupported_strand",
    "chromosome_mismatch",
]


class CombinedRequest(_StrictModel):
    """Top-level request combining a DNA sequence and a genetic change."""

    input_type: Literal["combined"] = "combined"
    sequence: SequencePayload
    variant: VariantInput
    research_question: str

    # Filled automatically to tell downstream steps whether mapping is valid
    can_map_variant_to_sequence: bool = False
    mapping_status: MappingStatus = "unanchored"
    mapping_message: str = ""

    @field_validator("research_question")
    @classmethod
    def _check_question(cls, value: str) -> str:
        return _clean_required_text(value, label="Research question")

    @model_validator(mode="after")
    def _check_consistency(self) -> CombinedRequest:
        seq = self.sequence
        var = self.variant

        if (
            seq.genome_assembly is not None
            and var.genome_assembly is not None
            and seq.genome_assembly != var.genome_assembly
        ):
            raise ValueError(
                f"Genome map versions do not match: sequence has '{seq.genome_assembly}', "
                f"but variant has '{var.genome_assembly}'."
            )

        if (
            seq.organism is not None
            and var.organism is not None
            and seq.organism.lower() != var.organism.lower()
        ):
            raise ValueError(
                f"Organism (species) names do not match: sequence has '{seq.organism}', "
                f"but variant has '{var.organism}'."
            )

        if not isinstance(var, GenomicCoordinateVariant) or not seq.is_coordinate_anchored:
            self.can_map_variant_to_sequence = False
            self.mapping_status = "unanchored"
            self.mapping_message = (
                "Cannot map the genetic change onto this DNA snippet automatically "
                "because full map location context (species, map version, chromosome, "
                "starting position, and strand) is not available for both inputs."
            )
            return self

        assert seq.chromosome is not None
        assert seq.start_position is not None
        assert seq.normalized_sequence is not None

        if seq.chromosome != var.chromosome:
            self.can_map_variant_to_sequence = False
            self.mapping_status = "chromosome_mismatch"
            self.mapping_message = (
                f"Cannot map: sequence is on chromosome '{seq.chromosome}', "
                f"but variant is on chromosome '{var.chromosome}'."
            )
            return self

        if seq.strand != "+":
            self.can_map_variant_to_sequence = False
            self.mapping_status = "unsupported_strand"
            self.mapping_message = (
                "Sequence is on the reverse ('-') strand; automatic letter comparison "
                "is only performed on the forward ('+') strand right now."
            )
            return self

        window_end = seq.start_position + len(seq.normalized_sequence) - 1
        var_end = var.position + len(var.reference_allele) - 1
        if var.position < seq.start_position or var_end > window_end:
            self.can_map_variant_to_sequence = False
            self.mapping_status = "outside_window"
            self.mapping_message = (
                f"Variant position {var.position}..{var_end} is outside the provided "
                f"DNA snippet range {seq.start_position}..{window_end}."
            )
            return self

        check = check_reference_allele_match(
            reference_window=seq.normalized_sequence,
            window_start_position=seq.start_position,
            variant_position=var.position,
            expected_ref_allele=var.reference_allele,
        )
        self.can_map_variant_to_sequence = True
        self.mapping_status = "matched" if check.matches else "ref_mismatch"
        self.mapping_message = check.message
        return self


class CompareSequenceItem(_StrictModel):
    """One labeled DNA sequence inside a multi-sequence comparison request."""

    label: str | None = None
    sequence: str
    sequence_format: Literal["raw", "fasta", "auto"] = "auto"
    organism: str | None = None
    genome_assembly: str | None = None

    # Filled automatically after checking the DNA text
    resolved_format: Literal["raw", "fasta"] | None = None
    fasta_header: str | None = None
    normalized_sequence: str | None = None
    sequence_length: int | None = None
    checksum_sha256: str | None = None
    contains_unknown_bases: bool | None = None

    @field_validator("label", "organism", "genome_assembly")
    @classmethod
    def _check_optional(cls, value: str | None) -> str | None:
        return _clean_optional_text(value)

    @model_validator(mode="after")
    def _parse_and_check(self) -> CompareSequenceItem:
        parsed = parse_dna_sequence(
            self.sequence,
            sequence_format=self.sequence_format,
            allow_unknown_n=True,
        )
        self.resolved_format = parsed.sequence_format
        self.fasta_header = parsed.header
        self.normalized_sequence = parsed.normalized_sequence
        self.sequence_length = parsed.length
        self.checksum_sha256 = parsed.checksum_sha256
        self.contains_unknown_bases = parsed.contains_unknown_bases
        if self.label is None and parsed.header:
            self.label = parsed.header[:60]
        return self


class CompareRequest(_StrictModel):
    """Top-level request comparing two or more DNA sequences."""

    input_type: Literal["compare"] = "compare"
    sequences: list[CompareSequenceItem] = Field(min_length=2, max_length=20)
    research_question: str

    @field_validator("research_question")
    @classmethod
    def _check_question(cls, value: str) -> str:
        return _clean_required_text(value, label="Research question")

    @model_validator(mode="after")
    def _ensure_unique_labels(self) -> CompareRequest:
        seen: dict[str, int] = {}
        for idx, item in enumerate(self.sequences, start=1):
            base = (item.label or f"Sequence {idx}").strip()
            count = seen.get(base, 0) + 1
            seen[base] = count
            item.label = base if count == 1 else f"{base} ({count})"
        return self


ResearchRequest = Annotated[
    SequenceRequest | VariantRequest | CombinedRequest | CompareRequest,
    Field(discriminator="input_type"),
]
ResearchRequestAdapter: TypeAdapter[ResearchRequest] = TypeAdapter(ResearchRequest)
