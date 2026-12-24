"""Unit tests for preserved prototype helpers in biomind_pipeline_test.py."""

import inspect
from pathlib import Path

import biomind_pipeline_test as pipeline


def test_pipeline_uses_pymupdf_not_fitz() -> None:
    """Phase 0 requires replacing deprecated fitz import with pymupdf."""
    source = inspect.getsource(pipeline)
    assert "import fitz" not in source
    assert "fitz.open" not in source
    assert "import pymupdf" in source
    assert "pymupdf.open" in source


def test_split_dna_short_and_long_sequences() -> None:
    """DNA splitter keeps short sequences intact and overlaps long sequences."""
    short = "ATGC" * 20
    assert pipeline.split_dna(short) == [short]

    long_seq = "A" * 900
    chunks = pipeline.split_dna(long_seq)
    assert len(chunks) == 3
    assert all(len(chunk) <= pipeline.DNA_CHUNK_SIZE for chunk in chunks)
    # Overlap region between consecutive chunks matches DNA_CHUNK_OVERLAP
    assert chunks[0][-pipeline.DNA_CHUNK_OVERLAP :] == chunks[1][: pipeline.DNA_CHUNK_OVERLAP]


def test_split_text_empty_and_bounded() -> None:
    """Text splitter handles whitespace-only input and respects chunk bounds."""
    assert pipeline.split_text("   \n\t  ") == []

    sentence = "Genomic variants can alter transcript splicing or protein stability. "
    text = sentence * 40
    chunks = pipeline.split_text(text, chunk_size=300, overlap=50)
    assert len(chunks) > 1
    assert all(0 < len(chunk) <= 300 for chunk in chunks)


def test_read_document_txt_and_sample_pdf(tmp_path: Path) -> None:
    """read_document reads text files and extracts text from sample PDF via pymupdf."""
    sample_txt = tmp_path / "note.txt"
    sample_txt.write_text("BioMind research note", encoding="utf-8")
    assert pipeline.read_document(sample_txt) == "BioMind research note"

    sample_pdf = Path("data/research_docs/paper3.pdf")
    assert sample_pdf.is_file()
    extracted = pipeline.read_document(sample_pdf)
    assert "DNA" in extracted
    assert len(extracted) > 500
