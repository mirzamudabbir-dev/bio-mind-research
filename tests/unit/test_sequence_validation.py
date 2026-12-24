"""Unit tests for the plain-text and FASTA DNA sequence checker."""

import hashlib

import pytest

from biomind.bioinformatics.sequence import (
    SequenceValidationError,
    parse_dna_sequence,
)


def test_raw_dna_lowercase_and_whitespace() -> None:
    raw = " atg c\n  gtta \t"
    parsed = parse_dna_sequence(raw, sequence_format="raw")

    assert parsed.original_input == raw
    assert parsed.sequence_format == "raw"
    assert parsed.header is None
    assert parsed.normalized_sequence == "ATGCGTTA"
    assert parsed.length == 8
    assert parsed.contains_unknown_bases is False
    expected_hash = hashlib.sha256(b"ATGCGTTA").hexdigest()
    assert parsed.checksum_sha256 == expected_hash


def test_fasta_header_and_wrapped_lines() -> None:
    fasta = ">sample_region test\natgcgcta\nTTGGNNcc\n"
    parsed = parse_dna_sequence(fasta, sequence_format="auto")

    assert parsed.original_input == fasta
    assert parsed.sequence_format == "fasta"
    assert parsed.header == "sample_region test"
    assert parsed.normalized_sequence == "ATGCGCTATTGGNNCC"
    assert parsed.length == 16
    assert parsed.contains_unknown_bases is True


def test_empty_and_header_only_rejected() -> None:
    with pytest.raises(SequenceValidationError, match="cannot be empty"):
        parse_dna_sequence("   \n\t ")

    with pytest.raises(SequenceValidationError, match="no letters"):
        parse_dna_sequence(">empty_record\n\n  ")


def test_invalid_letters_rejected() -> None:
    with pytest.raises(SequenceValidationError, match="Invalid DNA character"):
        parse_dna_sequence("ATGCZ1")


def test_unknown_n_can_be_disallowed() -> None:
    with pytest.raises(SequenceValidationError, match="Only A, C, G, T are allowed"):
        parse_dna_sequence("ATGCN", allow_unknown_n=False)


def test_format_mismatch_and_multiple_fasta_rejected() -> None:
    with pytest.raises(SequenceValidationError, match="must start with a '>'"):
        parse_dna_sequence("ATGCATGC", sequence_format="fasta")

    with pytest.raises(SequenceValidationError, match="Choose 'fasta'"):
        parse_dna_sequence(">seq1\nATGC", sequence_format="raw")

    with pytest.raises(SequenceValidationError, match="Only one DNA sequence"):
        parse_dna_sequence(">seq1\nATGC\n>seq2\nGGTT", sequence_format="fasta")


def test_same_cleaned_dna_has_same_fingerprint() -> None:
    a = parse_dna_sequence("atgc ggtt")
    b = parse_dna_sequence(">copy\nATGCGGTT")
    assert a.checksum_sha256 == b.checksum_sha256
