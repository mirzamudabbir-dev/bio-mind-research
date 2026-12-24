"""Ingest a document once into Cloudflare R2 and PostgreSQL/pgvector."""

from __future__ import annotations

from pathlib import Path

from biomind.persistence.r2 import R2Storage
from biomind.rag.chunking import DEFAULT_CHUNK_OVERLAP, DEFAULT_CHUNK_SIZE, chunk_document
from biomind.rag.embeddings import EmbedderProtocol
from biomind.rag.parsing import parse_document_bytes
from biomind.rag.retrieval.postgres_store import IngestResult, PostgresRAGStore


def ingest_bytes_to_rag(
    data: bytes,
    *,
    filename: str,
    store: PostgresRAGStore,
    embedder: EmbedderProtocol,
    r2_storage: R2Storage | None = None,
    r2_prefix: str = "documents",
    source_key: str | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> IngestResult:
    """Optionally upload to R2, parse, chunk, and save embeddings once in Postgres."""
    uploaded_file_id: int | None = None
    if r2_storage is not None:
        stored = r2_storage.upload_bytes(data, filename=filename, prefix=r2_prefix)
        uploaded_file_id = store.upsert_uploaded_file(
            bucket_name=stored.bucket_name,
            object_key=stored.object_key,
            original_filename=stored.original_filename,
            content_type=stored.content_type,
            size_bytes=stored.size_bytes,
            checksum_sha256=stored.checksum_sha256,
        )

    parsed = parse_document_bytes(data, filename=filename, source_key=source_key or filename)
    chunks = chunk_document(parsed, chunk_size=chunk_size, overlap=overlap)
    return store.ingest_document(
        parsed,
        chunks,
        embedder,
        uploaded_file_id=uploaded_file_id,
    )


def ingest_file_to_rag(
    path: Path,
    *,
    store: PostgresRAGStore,
    embedder: EmbedderProtocol,
    r2_storage: R2Storage | None = None,
    r2_prefix: str = "documents",
    source_key: str | None = None,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> IngestResult:
    """Read a local file and ingest it once into R2 (optional) and Postgres/pgvector."""
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    return ingest_bytes_to_rag(
        path.read_bytes(),
        filename=path.name,
        store=store,
        embedder=embedder,
        r2_storage=r2_storage,
        r2_prefix=r2_prefix,
        source_key=source_key or path.name,
        chunk_size=chunk_size,
        overlap=overlap,
    )
