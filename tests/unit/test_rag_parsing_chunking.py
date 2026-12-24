"""Unit tests for document reading (PDF/XML/TXT/MD) and section-aware chunking."""

from pathlib import Path

import pytest

from biomind.rag.chunking import chunk_document
from biomind.rag.parsing import (
    PARSER_VERSION,
    UnsupportedDocumentError,
    parse_document_bytes,
    parse_document_file,
)


def test_parse_markdown_extracts_title_ids_and_sections() -> None:
    content = (
        "# Sample Genomics Note\n"
        "DOI: 10.1000/xyz123 PMID: 12345678 PMC9876543\n\n"
        "## Abstract\n"
        "This short note describes a research workflow for DNA studies.\n\n"
        "## Methods\n"
        + ("We checked sequence quality and recorded exact sources. " * 25)
    ).encode("utf-8")

    doc = parse_document_bytes(content, filename="note.md")
    assert doc.source_type == "md"
    assert doc.title == "Sample Genomics Note"
    assert doc.doi == "10.1000/xyz123"
    assert doc.pmid == "12345678"
    assert doc.pmcid == "PMC9876543"
    assert doc.parser_version == PARSER_VERSION

    chunks = chunk_document(doc, chunk_size=300, overlap=60)
    assert len(chunks) > 2
    assert any(c.section_title == "Abstract" for c in chunks)
    assert any(c.section_title == "Methods" for c in chunks)
    assert all(c.char_count <= 300 for c in chunks)
    assert all(c.metadata["doi"] == "10.1000/xyz123" for c in chunks)


def test_parse_xml_extracts_metadata_and_sections() -> None:
    xml_bytes = b"""<?xml version="1.0" encoding="UTF-8"?>
    <article>
      <front>
        <article-meta>
          <article-id pub-id-type="pmid">34567890</article-id>
          <article-id pub-id-type="doi">10.1038/example-2026</article-id>
          <title-group><article-title>XML Test Paper</article-title></title-group>
        </article-meta>
      </front>
      <body>
        <sec>
          <title>Abstract</title>
          <p>First paragraph in abstract.</p>
        </sec>
        <sec>
          <title>Results</title>
          <p>Measured result reported clearly.</p>
        </sec>
      </body>
    </article>
    """
    doc = parse_document_bytes(xml_bytes, filename="paper.xml")
    assert doc.source_type == "xml"
    assert doc.title == "XML Test Paper"
    assert doc.pmid == "34567890"
    assert doc.doi == "10.1038/example-2026"

    chunks = chunk_document(doc)
    assert len(chunks) == 2
    assert chunks[0].section_title == "Abstract"
    assert chunks[1].section_title == "Results"


def test_parse_sample_pdf_preserves_pages_and_chunks() -> None:
    sample_pdf = Path("data/research_docs/paper3.pdf")
    doc = parse_document_file(sample_pdf)

    assert doc.source_type == "pdf"
    assert len(doc.pages) == 6
    assert doc.pages[0].page_number == 1

    chunks = chunk_document(doc)
    assert len(chunks) > 5
    assert all(c.page_start is not None and c.page_start >= 1 for c in chunks)
    assert all(c.metadata["source_key"] == "paper3.pdf" for c in chunks)


def test_unsupported_and_empty_document_rejected() -> None:
    with pytest.raises(UnsupportedDocumentError, match="empty"):
        parse_document_bytes(b"", filename="empty.txt")

    with pytest.raises(UnsupportedDocumentError, match="Unsupported file type"):
        parse_document_bytes(b"abc", filename="data.exe")


def test_invalid_chunk_overlap_rejected() -> None:
    doc = parse_document_bytes(b"Hello world", filename="small.txt")
    with pytest.raises(ValueError, match="overlap"):
        chunk_document(doc, chunk_size=100, overlap=100)
