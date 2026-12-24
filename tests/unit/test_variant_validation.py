"""Unit tests for genetic change (variant) format checks and allele comparison."""

import pytest

from biomind.bioinformatics.variants import (
    VariantValidationError,
    check_reference_allele_match,
    normalize_chromosome,
    normalize_rsid,
    validate_allele,
    validate_genome_assembly,
    validate_hgvs_syntax,
)


def test_normalize_rsid_valid_and_invalid() -> None:
    assert normalize_rsid(" RS121912651 ") == "rs121912651"
    for bad in ["", "rs", "rs0", "12345", "rs12abc"]:
        with pytest.raises(VariantValidationError, match="Invalid rsID"):
            normalize_rsid(bad)


def test_validate_hgvs_syntax_valid_and_invalid() -> None:
    assert validate_hgvs_syntax(" NC_000017.11:g.7674220C>T ") == "NC_000017.11:g.7674220C>T"
    assert validate_hgvs_syntax("NM_000546.6:c.743G>A") == "NM_000546.6:c.743G>A"
    assert validate_hgvs_syntax("NP_000537.3:p.Arg248Gln") == "NP_000537.3:p.Arg248Gln"

    for bad in ["", "NM_000546.6 c.743G>A", "chr17:7674220C>T", "invalid"]:
        with pytest.raises(VariantValidationError):
            validate_hgvs_syntax(bad)


def test_genome_assembly_required() -> None:
    assert validate_genome_assembly(" GRCh38 ") == "GRCh38"
    with pytest.raises(VariantValidationError, match="never guesses"):
        validate_genome_assembly(None)
    with pytest.raises(VariantValidationError, match="cannot be empty"):
        validate_genome_assembly("   ")


def test_normalize_chromosome() -> None:
    assert normalize_chromosome("chr17") == "17"
    assert normalize_chromosome("chrx") == "X"
    assert normalize_chromosome("chrM") == "MT"
    assert normalize_chromosome("GL000195.1") == "GL000195.1"

    for bad in ["", "   ", "chr 17", "17!"]:
        with pytest.raises(VariantValidationError):
            normalize_chromosome(bad)


def test_validate_allele() -> None:
    assert validate_allele(" acgt ", label="reference allele") == "ACGT"
    for bad in ["", "N", "ATGZ", "12"]:
        with pytest.raises(VariantValidationError):
            validate_allele(bad, label="reference allele")


def test_reference_allele_match_and_mismatch() -> None:
    ok = check_reference_allele_match(
        reference_window="ATGGCAT",
        window_start_position=100,
        variant_position=103,
        expected_ref_allele="g",
    )
    assert ok.matches is True
    assert ok.observed_ref_allele == "G"

    mismatch = check_reference_allele_match(
        reference_window="ATGGCAT",
        window_start_position=100,
        variant_position=103,
        expected_ref_allele="C",
    )
    assert mismatch.matches is False
    assert mismatch.observed_ref_allele == "G"
    assert "Mismatch" in mismatch.message


def test_reference_allele_out_of_window_raises() -> None:
    with pytest.raises(VariantValidationError, match="falls outside"):
        check_reference_allele_match(
            reference_window="ATGC",
            window_start_position=10,
            variant_position=20,
            expected_ref_allele="A",
        )
