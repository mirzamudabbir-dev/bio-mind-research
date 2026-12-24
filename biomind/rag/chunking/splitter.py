"""Section-aware text splitter keeping page numbers, section titles, and source info.

Defaults follow ANTIGRAVITY_BUILD_GUIDE.md Section 6.1:
- Target chunk size: 800 characters
- Overlap: 150 characters
Prefers paragraph, sentence, and word breaks so text stays readable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from biomind.rag.parsing.documents import ParsedDocument

DEFAULT_CHUNK_SIZE = 800
DEFAULT_CHUNK_OVERLAP = 150

_MARKDOWN_HEADING_RE = re.compile(r"^#{1,6}\s+(.+)$")
_SCIENTIFIC_HEADING_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+)?"
    r"(abstract|introduction|background|methods|materials and methods|"
    r"results|discussion|conclusions?|references|acknowledgements?|limitations)$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class DocumentChunk:
    """One searchable text piece traced back to its exact document, section, and page."""

    chunk_index: int
    section_title: str | None
    page_start: int | None
    page_end: int | None
    text: str
    char_count: int
    metadata: dict[str, Any] = field(default_factory=dict)


def _detect_heading(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or len(stripped) > 120:
        return None
    md_match = _MARKDOWN_HEADING_RE.match(stripped)
    if md_match:
        return md_match.group(1).strip()
    if _SCIENTIFIC_HEADING_RE.match(stripped.rstrip(":")):
        return stripped.rstrip(":").strip()
    return None


def _split_block(text: str, *, chunk_size: int, overlap: int) -> list[str]:
    clean = re.sub(r"[ \t]+", " ", text).strip()
    if not clean:
        return []
    if len(clean) <= chunk_size:
        return [clean]

    pieces: list[str] = []
    start = 0
    while start < len(clean):
        end = min(start + chunk_size, len(clean))
        if end < len(clean):
            for sep in ("\n\n", ". ", " "):
                boundary = clean.rfind(sep, start, end)
                if boundary > start + chunk_size // 2:
                    end = boundary + (1 if sep == ". " else 0)
                    break

        piece = clean[start:end].strip()
        if piece:
            pieces.append(piece)

        if end >= len(clean):
            break
        start = max(end - overlap, start + 1)

    return pieces


def chunk_document(
    document: ParsedDocument,
    *,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[DocumentChunk]:
    """Split a parsed document into overlapping chunks preserving section and page info."""
    if chunk_size < 1:
        raise ValueError("chunk_size must be at least 1.")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be >= 0 and smaller than chunk_size.")

    sections: list[tuple[str | None, int | None, int | None, list[str]]] = []
    current_title: str | None = None
    current_pages: list[int] = []
    current_lines: list[str] = []

    def flush() -> None:
        nonlocal current_lines, current_pages
        body = "\n".join(current_lines).strip()
        if body:
            p_start = min(current_pages) if current_pages else None
            p_end = max(current_pages) if current_pages else None
            sections.append((current_title, p_start, p_end, [body]))
        current_lines = []
        current_pages = []

    for page in document.pages:
        for raw_line in page.text.splitlines():
            heading = _detect_heading(raw_line)
            if heading is not None:
                flush()
                current_title = heading
                if page.page_number is not None:
                    current_pages.append(page.page_number)
                continue
            stripped = raw_line.strip()
            if stripped:
                current_lines.append(stripped)
                if page.page_number is not None:
                    current_pages.append(page.page_number)
            elif current_lines:
                current_lines.append("")

    flush()

    base_meta = {
        "source_key": document.source_key,
        "source_type": document.source_type,
        "title": document.title,
        "doi": document.doi,
        "pmid": document.pmid,
        "pmcid": document.pmcid,
        "content_checksum": document.content_checksum,
        "parser_version": document.parser_version,
    }

    chunks: list[DocumentChunk] = []
    for sec_title, p_start, p_end, bodies in sections:
        text_block = "\n\n".join(bodies)
        for piece in _split_block(text_block, chunk_size=chunk_size, overlap=overlap):
            chunks.append(
                DocumentChunk(
                    chunk_index=len(chunks),
                    section_title=sec_title,
                    page_start=p_start,
                    page_end=p_end,
                    text=piece,
                    char_count=len(piece),
                    metadata={**base_meta, "section_title": sec_title},
                )
            )
    return chunks
