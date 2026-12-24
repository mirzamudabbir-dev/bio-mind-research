"""Read PDF, XML, TXT, and Markdown files while keeping source metadata and page numbers.

Uses:
- pymupdf (never deprecated fitz) for PDF files.
- lxml with safe XML settings (no external entities, no network access) for XML files.
- UTF-8 text reading for TXT and Markdown files.

Never invents missing metadata (DOI, PMID, PMCID, or title stay None when not found).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pymupdf

PARSER_VERSION = "biomind-parser-v1"
SUPPORTED_EXTENSIONS = frozenset({".pdf", ".xml", ".txt", ".md"})

_DOI_RE = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)\b")
_PMID_RE = re.compile(r"\bPMID\s*[:#]?\s*(\d{5,9})\b", re.IGNORECASE)
_PMCID_RE = re.compile(r"\b(PMC\d{5,9})\b")


class UnsupportedDocumentError(ValueError):
    """Raised when a file extension is not supported or content is unreadable."""


@dataclass(frozen=True)
class ParsedPage:
    """Extracted text for one page or logical section block."""

    page_number: int | None
    text: str


@dataclass(frozen=True)
class ParsedDocument:
    """Extracted text plus source metadata and content fingerprint."""

    source_key: str
    source_type: str
    title: str | None
    doi: str | None
    pmid: str | None
    pmcid: str | None
    content_checksum: str
    parser_version: str
    pages: tuple[ParsedPage, ...]
    metadata: dict[str, Any] = field(default_factory=dict)


def _extract_identifiers(text: str) -> tuple[str | None, str | None, str | None]:
    doi_match = _DOI_RE.search(text)
    pmid_match = _PMID_RE.search(text)
    pmcid_match = _PMCID_RE.search(text)
    doi = doi_match.group(1).rstrip(".,;)") if doi_match else None
    pmid = pmid_match.group(1) if pmid_match else None
    pmcid = pmcid_match.group(1) if pmcid_match else None
    return doi, pmid, pmcid


def _parse_pdf(data: bytes) -> tuple[str | None, str | None, str | None, str | None, tuple[ParsedPage, ...]]:
    doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        meta = doc.metadata or {}
        raw_title = (meta.get("title") or "").strip()
        title = raw_title if raw_title else None

        pages: list[ParsedPage] = []
        for idx, page in enumerate(doc, start=1):
            text = (page.get_text("text") or "").strip()
            if text:
                pages.append(ParsedPage(page_number=idx, text=text))

        first_text = pages[0].text[:4000] if pages else ""
        doi, pmid, pmcid = _extract_identifiers(first_text)
        return title, doi, pmid, pmcid, tuple(pages)
    finally:
        doc.close()


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _parse_xml(data: bytes) -> tuple[str | None, str | None, str | None, str | None, tuple[ParsedPage, ...]]:
    from lxml import etree

    parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False)
    root = etree.fromstring(data, parser=parser)

    title: str | None = None
    doi: str | None = None
    pmid: str | None = None
    pmcid: str | None = None
    blocks: list[str] = []

    for elem in root.iter():
        tag = _local_tag(elem.tag)
        if tag in {"article-title", "title"} and title is None:
            candidate = " ".join("".join(elem.itertext()).split())
            if candidate:
                title = candidate
        elif tag == "article-id":
            id_type = (elem.get("pub-id-type") or "").strip().lower()
            value = ("".join(elem.itertext())).strip()
            if not value:
                continue
            if id_type == "doi" and doi is None:
                doi = value
            elif id_type == "pmid" and pmid is None:
                pmid = value
            elif id_type == "pmc" and pmcid is None:
                pmcid = value if value.upper().startswith("PMC") else f"PMC{value}"
        elif tag == "sec":
            sec_title = ""
            sec_parts: list[str] = []
            for child in elem:
                child_tag = _local_tag(child.tag)
                if child_tag == "title" and not sec_title:
                    sec_title = " ".join("".join(child.itertext()).split())
                elif child_tag == "p":
                    para = " ".join("".join(child.itertext()).split())
                    if para:
                        sec_parts.append(para)
            if sec_title and sec_parts:
                blocks.append(f"{sec_title}\n" + "\n\n".join(sec_parts))

    if not blocks:
        # Fallback: gather all paragraph text or root text safely
        paragraphs = [
            " ".join("".join(elem.itertext()).split())
            for elem in root.iter()
            if _local_tag(elem.tag) == "p"
        ]
        blocks = [p for p in paragraphs if p]

    if not blocks:
        full_text = " ".join("".join(root.itertext()).split())
        if full_text:
            blocks = [full_text]

    pages = (ParsedPage(page_number=None, text="\n\n".join(blocks)),) if blocks else ()
    return title, doi, pmid, pmcid, pages


def _parse_text(data: bytes) -> tuple[str | None, str | None, str | None, str | None, tuple[ParsedPage, ...]]:
    text = data.decode("utf-8", errors="replace").strip()
    if not text:
        return None, None, None, None, ()

    title: str | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            title = stripped.lstrip("#").strip() or None
            break

    doi, pmid, pmcid = _extract_identifiers(text[:4000])
    return title, doi, pmid, pmcid, (ParsedPage(page_number=None, text=text),)


def parse_document_bytes(
    data: bytes,
    *,
    filename: str,
    source_key: str | None = None,
) -> ParsedDocument:
    """Parse raw bytes of a supported research document into pages and metadata."""
    if not data:
        raise UnsupportedDocumentError(f"Document '{filename}' is empty.")

    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise UnsupportedDocumentError(
            f"Unsupported file type '{suffix}' for '{filename}'. "
            f"Allowed: {', '.join(sorted(SUPPORTED_EXTENSIONS))}."
        )

    checksum = hashlib.sha256(data).hexdigest()
    if suffix == ".pdf":
        title, doi, pmid, pmcid, pages = _parse_pdf(data)
    elif suffix == ".xml":
        title, doi, pmid, pmcid, pages = _parse_xml(data)
    else:
        title, doi, pmid, pmcid, pages = _parse_text(data)

    return ParsedDocument(
        source_key=source_key or Path(filename).name,
        source_type=suffix.lstrip("."),
        title=title,
        doi=doi,
        pmid=pmid,
        pmcid=pmcid,
        content_checksum=checksum,
        parser_version=PARSER_VERSION,
        pages=pages,
        metadata={"filename": Path(filename).name},
    )


def parse_document_file(path: Path, *, source_key: str | None = None) -> ParsedDocument:
    """Read a local file and parse it into pages and metadata."""
    if not path.is_file():
        raise FileNotFoundError(f"Document file not found: {path}")
    return parse_document_bytes(
        path.read_bytes(),
        filename=path.name,
        source_key=source_key or path.name,
    )
