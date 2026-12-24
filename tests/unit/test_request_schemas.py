"""Unit tests for BioMind's typed Pydantic v2 input request schemas."""

import pytest
from pydantic import ValidationError

from biomind.schemas import (
    CombinedRequest,
    GenomicCoordinateVariant,
    HgvsVariant,
    ResearchRequestAdapter,
    RsidVariant,
    SequenceRequest,
    VariantRequest,
)


def test_sequence_request_raw_and_fasta() -> None:
    raw_req = ResearchRequestAdapter.validate_python(
        {
            "input_type": "sequence",
            "sequence": "atggaggagc cg\ncagtca",
            "sequence_format": "raw",
            "organism": "Homo sapiens",
            "genome_assembly": None,
            "research_question": "What is known about this sequence region?",
        }
    )
    assert isinstance(raw_req, SequenceRequest)
    assert raw_req.resolved_format == "raw"
    assert raw_req.normalized_sequence == "ATGGAGGAGCCGCAGTCA"
    assert raw_req.sequence_length == 18
    assert raw_req.checksum_sha256 is not None

    fasta_req = ResearchRequestAdapter.validate_python(
        {
            "input_type": "sequence",
            "sequence": ">region_1\nATGCTT\nGGCCAA",
            "sequence_format": "fasta",
            "research_question": "Does this match a known region?",
        }
    )
    assert isinstance(fasta_req, SequenceRequest)
    assert fasta_req.resolved_format == "fasta"
    assert fasta_req.fasta_header == "region_1"
    assert fasta_req.normalized_sequence == "ATGCTTGGCCAA"


def test_sequence_request_rejects_bad_input() -> None:
    with pytest.raises(ValidationError):
        SequenceRequest(
            sequence="ATGC123",
            sequence_format="raw",
            research_question="Check this DNA.",
        )

    with pytest.raises(ValidationError):
        SequenceRequest(
            sequence="ATGC",
            sequence_format="raw",
            research_question="   ",
        )

    with pytest.raises(ValidationError):
        SequenceRequest.model_validate(
            {
                "input_type": "sequence",
                "sequence": "ATGC",
                "research_question": "Check extra field.",
                "unexpected_field": True,
            }
        )


def test_variant_request_all_three_formats() -> None:
    rs_req = ResearchRequestAdapter.validate_python(
        {
            "input_type": "variant",
            "variant": {"representation": "rsid", "rsid": "RS121912651"},
            "research_question": "What evidence exists for this ID?",
        }
    )
    assert isinstance(rs_req, VariantRequest)
    assert isinstance(rs_req.variant, RsidVariant)
    assert rs_req.variant.rsid == "rs121912651"

    hgvs_req = ResearchRequestAdapter.validate_python(
        {
            "input_type": "variant",
            "variant": {
                "representation": "hgvs",
                "hgvs": "NC_000017.11:g.7674220C>T",
            },
            "research_question": "What evidence exists for this change?",
        }
    )
    assert isinstance(hgvs_req, VariantRequest)
    assert isinstance(hgvs_req.variant, HgvsVariant)

    coord_req = ResearchRequestAdapter.validate_python(
        {
            "input_type": "variant",
            "variant": {
                "representation": "genomic",
                "organism": "Homo sapiens",
                "genome_assembly": "GRCh38",
                "chromosome": "chr17",
                "position": 7674220,
                "reference_allele": "c",
                "alternate_allele": "t",
            },
            "research_question": "What evidence exists for this variant?",
        }
    )
    assert isinstance(coord_req, VariantRequest)
    assert isinstance(coord_req.variant, GenomicCoordinateVariant)
    assert coord_req.variant.chromosome == "17"
    assert coord_req.variant.reference_allele == "C"
    assert coord_req.variant.alternate_allele == "T"


def test_genomic_variant_rejects_missing_assembly_same_alleles_and_zero_pos() -> None:
    base = {
        "representation": "genomic",
        "organism": "Homo sapiens",
        "chromosome": "17",
        "position": 7674220,
        "reference_allele": "C",
        "alternate_allele": "T",
    }

    # Missing genome_assembly must be rejected
    with pytest.raises(ValidationError):
        VariantRequest.model_validate(
            {
                "input_type": "variant",
                "variant": base,
                "research_question": "Check missing map version.",
            }
        )

    # Identical original and new letters must be rejected
    with pytest.raises(ValidationError):
        VariantRequest.model_validate(
            {
                "input_type": "variant",
                "variant": {**base, "genome_assembly": "GRCh38", "alternate_allele": "C"},
                "research_question": "Check identical alleles.",
            }
        )

    # Position starts at 1, so 0 must be rejected
    with pytest.raises(ValidationError):
        VariantRequest.model_validate(
            {
                "input_type": "variant",
                "variant": {**base, "genome_assembly": "GRCh38", "position": 0},
                "research_question": "Check invalid position.",
            }
        )


def test_combined_request_unanchored_is_explicit() -> None:
    req = ResearchRequestAdapter.validate_python(
        {
            "input_type": "combined",
            "sequence": {
                "sequence": "ATGCCGTTAA",
                "sequence_format": "raw",
                "organism": "Homo sapiens",
                "genome_assembly": "GRCh38",
            },
            "variant": {
                "representation": "genomic",
                "organism": "Homo sapiens",
                "genome_assembly": "GRCh38",
                "chromosome": "17",
                "position": 7674220,
                "reference_allele": "C",
                "alternate_allele": "T",
            },
            "research_question": "Investigate both inputs together.",
        }
    )
    assert isinstance(req, CombinedRequest)
    assert req.sequence.is_coordinate_anchored is False
    assert req.can_map_variant_to_sequence is False
    assert req.mapping_status == "unanchored"


def test_combined_request_anchored_match_and_mismatch() -> None:
    matched = CombinedRequest.model_validate(
        {
            "input_type": "combined",
            "sequence": {
                "sequence": "ATGCCGTTAA",
                "organism": "Homo sapiens",
                "genome_assembly": "GRCh38",
                "chromosome": "17",
                "start_position": 100,
                "strand": "+",
            },
            "variant": {
                "representation": "genomic",
                "organism": "Homo sapiens",
                "genome_assembly": "GRCh38",
                "chromosome": "17",
                "position": 103,
                "reference_allele": "C",
                "alternate_allele": "T",
            },
            "research_question": "Check matching DNA letter.",
        }
    )
    assert matched.can_map_variant_to_sequence is True
    assert matched.mapping_status == "matched"

    mismatch = CombinedRequest.model_validate(
        {
            "input_type": "combined",
            "sequence": {
                "sequence": "ATGCCGTTAA",
                "organism": "Homo sapiens",
                "genome_assembly": "GRCh38",
                "chromosome": "17",
                "start_position": 100,
                "strand": "+",
            },
            "variant": {
                "representation": "genomic",
                "organism": "Homo sapiens",
                "genome_assembly": "GRCh38",
                "chromosome": "17",
                "position": 103,
                "reference_allele": "G",
                "alternate_allele": "T",
            },
            "research_question": "Check mismatched DNA letter.",
        }
    )
    assert mismatch.can_map_variant_to_sequence is True
    assert mismatch.mapping_status == "ref_mismatch"
    assert "Mismatch" in mismatch.mapping_message


def test_combined_request_outside_window_reverse_strand_and_chr_mismatch() -> None:
    base_seq = {
        "sequence": "ATGCCGTTAA",
        "organism": "Homo sapiens",
        "genome_assembly": "GRCh38",
        "chromosome": "17",
        "start_position": 100,
        "strand": "+",
    }
    base_var = {
        "representation": "genomic",
        "organism": "Homo sapiens",
        "genome_assembly": "GRCh38",
        "chromosome": "17",
        "position": 103,
        "reference_allele": "C",
        "alternate_allele": "T",
    }

    outside = CombinedRequest.model_validate(
        {
            "input_type": "combined",
            "sequence": base_seq,
            "variant": {**base_var, "position": 500},
            "research_question": "Check outside range.",
        }
    )
    assert outside.mapping_status == "outside_window"
    assert outside.can_map_variant_to_sequence is False

    rev = CombinedRequest.model_validate(
        {
            "input_type": "combined",
            "sequence": {**base_seq, "strand": "-"},
            "variant": base_var,
            "research_question": "Check reverse strand.",
        }
    )
    assert rev.mapping_status == "unsupported_strand"
    assert rev.can_map_variant_to_sequence is False

    chr_diff = CombinedRequest.model_validate(
        {
            "input_type": "combined",
            "sequence": base_seq,
            "variant": {**base_var, "chromosome": "1"},
            "research_question": "Check different chromosomes.",
        }
    )
    assert chr_diff.mapping_status == "chromosome_mismatch"
    assert chr_diff.can_map_variant_to_sequence is False


def test_combined_request_rejects_mismatched_assembly_and_organism() -> None:
    with pytest.raises(ValidationError, match="Genome map versions do not match"):
        CombinedRequest.model_validate(
            {
                "input_type": "combined",
                "sequence": {
                    "sequence": "ATGCCGTTAA",
                    "organism": "Homo sapiens",
                    "genome_assembly": "GRCh37",
                },
                "variant": {
                    "representation": "genomic",
                    "organism": "Homo sapiens",
                    "genome_assembly": "GRCh38",
                    "chromosome": "17",
                    "position": 7674220,
                    "reference_allele": "C",
                    "alternate_allele": "T",
                },
                "research_question": "Mismatch assembly check.",
            }
        )

    with pytest.raises(ValidationError, match="species"):
        CombinedRequest.model_validate(
            {
                "input_type": "combined",
                "sequence": {
                    "sequence": "ATGCCGTTAA",
                    "organism": "Mus musculus",
                    "genome_assembly": "GRCh38",
                },
                "variant": {
                    "representation": "genomic",
                    "organism": "Homo sapiens",
                    "genome_assembly": "GRCh38",
                    "chromosome": "17",
                    "position": 7674220,
                    "reference_allele": "C",
                    "alternate_allele": "T",
                },
                "research_question": "Mismatch species check.",
            }
        )
