"""Section-aware overlapping text chunking for scientific documents."""

from biomind.rag.chunking.splitter import (
    DEFAULT_CHUNK_OVERLAP,
    DEFAULT_CHUNK_SIZE,
    DocumentChunk,
    chunk_document,
)

__all__ = [
    "DEFAULT_CHUNK_OVERLAP",
    "DEFAULT_CHUNK_SIZE",
    "DocumentChunk",
    "chunk_document",
]
