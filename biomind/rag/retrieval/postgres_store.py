"""Persistent PostgreSQL + pgvector + Full-Text Search store and LangChain retriever.

Strict design rules:
- Document chunks ONLY store 384-dim text embeddings (never 768-dim DNABERT-2 vectors).
- Ingestion is idempotent by (source_key, content_checksum, parser_version,
  embedding_model, embedding_revision). Duplicates are skipped without re-embedding.
- Query-time search embeds ONLY the user's question and reuses stored vectors.
- Keeps dense, sparse, RRF, and reranker scores separate.
- Zero Redis, zero Celery.
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import ConfigDict

from biomind.models.config import TEXT_EMBEDDING_DIM
from biomind.rag.chunking import DocumentChunk
from biomind.rag.embeddings import EmbedderProtocol
from biomind.rag.parsing import ParsedDocument
from biomind.rag.reranking import RerankerProtocol
from biomind.rag.retrieval.rrf import RankedHit, reciprocal_rank_fusion


@dataclass(frozen=True)
class IngestResult:
    """Outcome of saving one parsed document into Postgres."""

    document_id: int
    source_key: str
    chunk_count: int
    skipped_duplicate: bool
    status: str


@dataclass(frozen=True)
class EvidencePassage:
    """One retrieved evidence passage with exact citation metadata and separate scores."""

    chunk_id: int
    document_id: int
    source_key: str
    title: str | None
    section_title: str | None
    page_start: int | None
    page_end: int | None
    doi: str | None
    pmid: str | None
    pmcid: str | None
    text: str
    dense_rank: int | None
    dense_score: float | None
    sparse_rank: int | None
    sparse_score: float | None
    rrf_score: float
    rerank_score: float | None
    final_rank: int
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_langchain_document(self) -> Document:
        """Convert to a LangChain Document preserving full citation and score metadata."""
        return Document(
            page_content=self.text,
            metadata={
                "chunk_id": self.chunk_id,
                "document_id": self.document_id,
                "source_key": self.source_key,
                "title": self.title,
                "section_title": self.section_title,
                "page_start": self.page_start,
                "page_end": self.page_end,
                "doi": self.doi,
                "pmid": self.pmid,
                "pmcid": self.pmcid,
                "dense_rank": self.dense_rank,
                "dense_score": self.dense_score,
                "sparse_rank": self.sparse_rank,
                "sparse_score": self.sparse_score,
                "rrf_score": self.rrf_score,
                "rerank_score": self.rerank_score,
                "final_rank": self.final_rank,
                **self.metadata,
            },
        )


@dataclass(frozen=True)
class SearchResponse:
    """Full search result plus the logged retrieval_runs ID."""

    retrieval_run_id: int
    query_text: str
    passages: list[EvidencePassage]
    duration_ms: float


def format_vector_literal(vector: Sequence[float], *, expected_dim: int = TEXT_EMBEDDING_DIM) -> str:
    """Validate dimension and finite values, then format as a pgvector literal."""
    if len(vector) != expected_dim:
        raise ValueError(
            f"Vector dimension mismatch: expected {expected_dim} for text embeddings, "
            f"got {len(vector)}. Never mix 768-dim DNABERT-2 vectors with 384-dim text vectors."
        )
    parts: list[str] = []
    for val in vector:
        num = float(val)
        if not math.isfinite(num):
            raise ValueError("Vector contains NaN or infinite values.")
        parts.append(f"{num:.8f}")
    return "[" + ",".join(parts) + "]"


class PostgresRAGStore:
    """Direct PostgreSQL + pgvector + FTS storage for BioMind Phase 2."""

    def __init__(self, connection: Any) -> None:
        self._conn = connection

    def upsert_uploaded_file(
        self,
        *,
        bucket_name: str,
        object_key: str,
        original_filename: str,
        content_type: str,
        size_bytes: int,
        checksum_sha256: str,
        user_id: str | None = None,
        project_id: int | None = None,
        metadata: Mapping[str, Any] | None = None,
    ) -> int:
        """Record an R2-stored file in public.uploaded_files (idempotent by bucket + key)."""
        sql = """
            insert into public.uploaded_files (
                bucket_name, object_key, original_filename, content_type,
                size_bytes, checksum_sha256, user_id, project_id, metadata
            )
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
            on conflict (bucket_name, object_key)
            do update set metadata = public.uploaded_files.metadata || excluded.metadata
            returning id;
        """
        with self._conn.cursor() as cur:
            cur.execute(
                sql,
                (
                    bucket_name,
                    object_key,
                    original_filename,
                    content_type,
                    size_bytes,
                    checksum_sha256,
                    user_id,
                    project_id,
                    json.dumps(dict(metadata or {})),
                ),
            )
            row = cur.fetchone()
        self._conn.commit()
        return int(row[0])

    def ingest_document(
        self,
        document: ParsedDocument,
        chunks: Sequence[DocumentChunk],
        embedder: EmbedderProtocol,
        *,
        uploaded_file_id: int | None = None,
        publication_id: int | None = None,
        user_id: str | None = None,
        project_id: int | None = None,
        is_shared_sample: bool = False,
        access_scope: str | None = None,
    ) -> IngestResult:
        """Save a document and its chunks once; skip if already ingested with same fingerprint."""
        if embedder.dimension != TEXT_EMBEDDING_DIM:
            raise ValueError(
                f"Text embedder must produce {TEXT_EMBEDDING_DIM}-dim vectors, "
                f"got {embedder.dimension}."
            )
        resolved_scope = access_scope or (
            "shared_all"
            if is_shared_sample
            else "projects"
            if project_id is not None
            else "personal"
        )
        if resolved_scope not in {"personal", "projects", "shared_all"}:
            raise ValueError(f"Invalid access_scope: {resolved_scope!r}.")

        check_sql = """
            select id, ingestion_status, chunk_count
            from public.documents
            where source_key = %s
              and content_checksum = %s
              and parser_version = %s
              and embedding_model = %s
              and embedding_revision = %s;
        """
        with self._conn.cursor() as cur:
            cur.execute(
                check_sql,
                (
                    document.source_key,
                    document.content_checksum,
                    document.parser_version,
                    embedder.model_id,
                    embedder.revision,
                ),
            )
            existing = cur.fetchone()

        if existing is not None and existing[1] == "completed":
            return IngestResult(
                document_id=int(existing[0]),
                source_key=document.source_key,
                chunk_count=int(existing[2]),
                skipped_duplicate=True,
                status="completed",
            )

        if existing is None:
            insert_doc_sql = """
                insert into public.documents (
                    uploaded_file_id, publication_id, source_key, source_type, title,
                    content_checksum, parser_version, embedding_model, embedding_revision,
                    ingestion_status, user_id, project_id, is_shared_sample, access_scope, metadata
                )
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'processing', %s, %s, %s, %s, %s::jsonb)
                returning id;
            """
            with self._conn.cursor() as cur:
                cur.execute(
                    insert_doc_sql,
                    (
                        uploaded_file_id,
                        publication_id,
                        document.source_key,
                        document.source_type,
                        document.title,
                        document.content_checksum,
                        document.parser_version,
                        embedder.model_id,
                        embedder.revision,
                        user_id,
                        project_id,
                        is_shared_sample,
                        resolved_scope,
                        json.dumps(document.metadata),
                    ),
                )
                document_id = int(cur.fetchone()[0])
                if project_id is not None and resolved_scope == "projects":
                    cur.execute(
                        """
                        insert into public.document_project_shares (document_id, project_id, shared_by)
                        values (%s, %s, %s)
                        on conflict (document_id, project_id) do nothing;
                        """,
                        (document_id, project_id, user_id),
                    )
            self._conn.commit()
        else:
            document_id = int(existing[0])
            with self._conn.cursor() as cur:
                cur.execute(
                    "delete from public.document_chunks where document_id = %s;",
                    (document_id,),
                )
                cur.execute(
                    "update public.documents set ingestion_status = 'processing', error_message = null, updated_at = now() where id = %s;",
                    (document_id,),
                )
            self._conn.commit()

        try:
            texts = [chunk.text for chunk in chunks]
            vectors = embedder.embed_texts(texts) if texts else []
            if len(vectors) != len(chunks):
                raise ValueError(
                    f"Embedder returned {len(vectors)} vectors for {len(chunks)} chunks."
                )

            insert_chunk_sql = """
                insert into public.document_chunks (
                    document_id, chunk_index, section_title, page_start, page_end,
                    chunk_text, embedding, embedding_model, embedding_revision, metadata
                )
                values (%s, %s, %s, %s, %s, %s, %s::extensions.vector(384), %s, %s, %s::jsonb);
            """
            chunk_rows = [
                (
                    document_id,
                    chunk.chunk_index,
                    chunk.section_title,
                    chunk.page_start,
                    chunk.page_end,
                    chunk.text,
                    format_vector_literal(vec, expected_dim=TEXT_EMBEDDING_DIM),
                    embedder.model_id,
                    embedder.revision,
                    json.dumps(chunk.metadata),
                )
                for chunk, vec in zip(chunks, vectors)
            ]
            with self._conn.cursor() as cur:
                if chunk_rows:
                    if hasattr(cur, "executemany"):
                        cur.executemany(insert_chunk_sql, chunk_rows)
                    else:
                        for row in chunk_rows:
                            cur.execute(insert_chunk_sql, row)
                cur.execute(
                    """
                    update public.documents
                    set ingestion_status = 'completed',
                        chunk_count = %s,
                        error_message = null,
                        updated_at = now()
                    where id = %s;
                    """,
                    (len(chunks), document_id),
                )
            self._conn.commit()
            return IngestResult(
                document_id=document_id,
                source_key=document.source_key,
                chunk_count=len(chunks),
                skipped_duplicate=False,
                status="completed",
            )
        except Exception as error:
            self._conn.rollback()
            with self._conn.cursor() as cur:
                cur.execute(
                    """
                    update public.documents
                    set ingestion_status = 'failed',
                        error_message = %s,
                        updated_at = now()
                    where id = %s;
                    """,
                    (str(error)[:1000], document_id),
                )
            self._conn.commit()
            raise

    def hybrid_search(
        self,
        query_text: str,
        embedder: EmbedderProtocol,
        *,
        reranker: RerankerProtocol | None = None,
        dense_top_k: int = 10,
        sparse_top_k: int = 10,
        final_top_k: int = 5,
        rrf_k: int = 60,
        metadata_filters: Mapping[str, Any] | None = None,
        owner_user_id: str | None = None,
        allowed_project_ids: Sequence[int] | None = None,
        include_shared_samples: bool = True,
    ) -> SearchResponse:
        """Search stored vectors (pgvector) + keywords (FTS), fuse via RRF, optionally rerank."""
        cleaned_query = query_text.strip()
        if not cleaned_query:
            raise ValueError("Search query cannot be empty.")

        start = time.perf_counter()
        query_vec = embedder.embed_query(cleaned_query)
        vec_literal = format_vector_literal(query_vec, expected_dim=TEXT_EMBEDDING_DIM)

        filters = dict(metadata_filters or {})
        extra_clauses: list[str] = []
        extra_params: list[Any] = []
        if filters:
            extra_clauses.append("c.metadata @> %s::jsonb")
            extra_params.append(json.dumps(filters))

        # Project/personal/global privacy scoping when caller passes user or project context.
        if owner_user_id is not None or allowed_project_ids is not None:
            scope_parts: list[str] = []
            if include_shared_samples:
                scope_parts.append("(d.is_shared_sample = true or d.access_scope = 'shared_all')")
            if allowed_project_ids:
                proj_list = list(allowed_project_ids)
                scope_parts.append(
                    "(d.project_id = any(%s) or exists ("
                    "select 1 from public.document_project_shares dps "
                    "where dps.document_id = d.id and dps.project_id = any(%s)"
                    "))"
                )
                extra_params.extend([proj_list, proj_list])
            if owner_user_id is not None:
                scope_parts.append("(d.user_id = %s and d.project_id is null and d.access_scope = 'personal')")
                extra_params.append(owner_user_id)
            if scope_parts:
                extra_clauses.append("(" + " or ".join(scope_parts) + ")")
            else:
                extra_clauses.append("false")

        filter_clause = (" and " + " and ".join(extra_clauses)) if extra_clauses else ""
        filter_params: tuple[Any, ...] = tuple(extra_params)

        dense_sql = f"""
            select
                c.id,
                c.document_id,
                d.source_key,
                d.title,
                c.section_title,
                c.page_start,
                c.page_end,
                c.chunk_text,
                c.metadata,
                1.0 - (c.embedding <=> %s::extensions.vector(384)) as similarity
            from public.document_chunks c
            join public.documents d on d.id = c.document_id
            where d.ingestion_status = 'completed'
              and c.embedding_model = %s
              and c.embedding_revision = %s
              {filter_clause}
            order by c.embedding <=> %s::extensions.vector(384) asc
            limit %s;
        """

        sparse_sql = f"""
            select
                c.id,
                c.document_id,
                d.source_key,
                d.title,
                c.section_title,
                c.page_start,
                c.page_end,
                c.chunk_text,
                c.metadata,
                ts_rank_cd(c.search_vector, websearch_to_tsquery('english', %s)) as lexical_score
            from public.document_chunks c
            join public.documents d on d.id = c.document_id
            where d.ingestion_status = 'completed'
              and c.search_vector @@ websearch_to_tsquery('english', %s)
              {filter_clause}
            order by lexical_score desc
            limit %s;
        """

        rows_by_id: dict[int, tuple[Any, ...]] = {}
        dense_hits: list[RankedHit] = []
        sparse_hits: list[RankedHit] = []

        with self._conn.cursor() as cur:
            if dense_top_k > 0:
                cur.execute(
                    dense_sql,
                    (
                        vec_literal,
                        embedder.model_id,
                        embedder.revision,
                        *filter_params,
                        vec_literal,
                        dense_top_k,
                    ),
                )
                for row in cur.fetchall():
                    chunk_id = int(row[0])
                    rows_by_id[chunk_id] = row
                    dense_hits.append(RankedHit(chunk_id=chunk_id, score=float(row[9])))

            if sparse_top_k > 0:
                cur.execute(
                    sparse_sql,
                    (
                        cleaned_query,
                        cleaned_query,
                        *filter_params,
                        sparse_top_k,
                    ),
                )
                for row in cur.fetchall():
                    chunk_id = int(row[0])
                    rows_by_id.setdefault(chunk_id, row)
                    sparse_hits.append(RankedHit(chunk_id=chunk_id, score=float(row[9])))

        fused = reciprocal_rank_fusion(dense_hits, sparse_hits, rrf_k=rrf_k)

        candidates: list[EvidencePassage] = []
        for idx, item in enumerate(fused, start=1):
            row = rows_by_id[item.chunk_id]
            meta = row[8] if isinstance(row[8], dict) else json.loads(row[8] or "{}")
            candidates.append(
                EvidencePassage(
                    chunk_id=item.chunk_id,
                    document_id=int(row[1]),
                    source_key=str(row[2]),
                    title=row[3],
                    section_title=row[4],
                    page_start=row[5],
                    page_end=row[6],
                    doi=meta.get("doi"),
                    pmid=meta.get("pmid"),
                    pmcid=meta.get("pmcid"),
                    text=str(row[7]),
                    dense_rank=item.dense_rank,
                    dense_score=item.dense_score,
                    sparse_rank=item.sparse_rank,
                    sparse_score=item.sparse_score,
                    rrf_score=item.rrf_score,
                    rerank_score=None,
                    final_rank=idx,
                    metadata=meta,
                )
            )

        if reranker is not None and candidates:
            scores = reranker.score(cleaned_query, [c.text for c in candidates])
            rescored = [
                EvidencePassage(
                    chunk_id=c.chunk_id,
                    document_id=c.document_id,
                    source_key=c.source_key,
                    title=c.title,
                    section_title=c.section_title,
                    page_start=c.page_start,
                    page_end=c.page_end,
                    doi=c.doi,
                    pmid=c.pmid,
                    pmcid=c.pmcid,
                    text=c.text,
                    dense_rank=c.dense_rank,
                    dense_score=c.dense_score,
                    sparse_rank=c.sparse_rank,
                    sparse_score=c.sparse_score,
                    rrf_score=c.rrf_score,
                    rerank_score=float(score),
                    final_rank=0,
                    metadata=c.metadata,
                )
                for c, score in zip(candidates, scores)
            ]
            rescored.sort(key=lambda item: (-(item.rerank_score or 0.0), -item.rrf_score, item.chunk_id))
            candidates = rescored

        selected = [
            EvidencePassage(
                **{**c.__dict__, "final_rank": rank}
            )
            for rank, c in enumerate(candidates[:final_top_k], start=1)
        ]

        duration_ms = round((time.perf_counter() - start) * 1000.0, 2)

        with self._conn.cursor() as cur:
            cur.execute(
                """
                insert into public.retrieval_runs (
                    query_text, embedding_model, embedding_revision,
                    reranker_model, reranker_revision, rrf_k,
                    dense_top_k, sparse_top_k, final_top_k, filters, duration_ms
                )
                values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
                returning id;
                """,
                (
                    cleaned_query,
                    embedder.model_id,
                    embedder.revision,
                    reranker.model_id if reranker is not None else None,
                    reranker.revision if reranker is not None else None,
                    rrf_k,
                    dense_top_k,
                    sparse_top_k,
                    final_top_k,
                    json.dumps(filters),
                    duration_ms,
                ),
            )
            run_id = int(cur.fetchone()[0])
            result_rows = [
                (
                    run_id,
                    passage.chunk_id,
                    passage.dense_rank,
                    passage.dense_score,
                    passage.sparse_rank,
                    passage.sparse_score,
                    passage.rrf_score,
                    passage.rerank_score,
                    passage.final_rank,
                )
                for passage in selected
            ]
            if result_rows:
                result_sql = """
                    insert into public.retrieval_results (
                        retrieval_run_id, chunk_id, dense_rank, dense_score,
                        sparse_rank, sparse_score, rrf_score, rerank_score, final_rank
                    )
                    values (%s, %s, %s, %s, %s, %s, %s, %s, %s);
                """
                if hasattr(cur, "executemany"):
                    cur.executemany(result_sql, result_rows)
                else:
                    for row in result_rows:
                        cur.execute(result_sql, row)
        self._conn.commit()

        return SearchResponse(
            retrieval_run_id=run_id,
            query_text=cleaned_query,
            passages=selected,
            duration_ms=duration_ms,
        )


class BioMindHybridRetriever(BaseRetriever):
    """LangChain retriever backed by PostgresRAGStore (pgvector + FTS + RRF + reranking)."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    store: PostgresRAGStore
    embedder: Any
    reranker: Any = None
    dense_top_k: int = 10
    sparse_top_k: int = 10
    final_top_k: int = 5
    rrf_k: int = 60
    metadata_filters: dict[str, Any] | None = None
    owner_user_id: str | None = None
    allowed_project_ids: list[int] | None = None
    include_shared_samples: bool = True

    def _get_relevant_documents(
        self, query: str, *, run_manager: CallbackManagerForRetrieverRun
    ) -> list[Document]:
        response = self.store.hybrid_search(
            query,
            self.embedder,
            reranker=self.reranker,
            dense_top_k=self.dense_top_k,
            sparse_top_k=self.sparse_top_k,
            final_top_k=self.final_top_k,
            rrf_k=self.rrf_k,
            metadata_filters=self.metadata_filters,
            owner_user_id=self.owner_user_id,
            allowed_project_ids=self.allowed_project_ids,
            include_shared_samples=self.include_shared_samples,
        )
        return [passage.to_langchain_document() for passage in response.passages]
