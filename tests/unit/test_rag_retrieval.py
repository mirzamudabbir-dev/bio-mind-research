"""Offline unit tests for RRF, vector dimension checks, Postgres store, and LangChain retriever."""

import json
from typing import Any, Sequence

import pytest

from biomind.models.config import DNA_EMBEDDING_DIM, TEXT_EMBEDDING_DIM
from biomind.rag.chunking import chunk_document
from biomind.rag.parsing import parse_document_bytes
from biomind.rag.retrieval import (
    BioMindHybridRetriever,
    PostgresRAGStore,
    RankedHit,
    format_vector_literal,
    reciprocal_rank_fusion,
)


class _FakeEmbedder:
    model_id = "BAAI/bge-small-en-v1.5"
    revision = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
    dimension = TEXT_EMBEDDING_DIM

    def __init__(self) -> None:
        self.text_calls = 0
        self.query_calls = 0

    def embed_texts(self, texts: Sequence[str]) -> list[list[float]]:
        self.text_calls += 1
        return [[0.01] * TEXT_EMBEDDING_DIM for _ in texts]

    def embed_query(self, query: str) -> list[float]:
        self.query_calls += 1
        return [0.01] * TEXT_EMBEDDING_DIM


class _FakeReranker:
    model_id = "BAAI/bge-reranker-base"
    revision = "2cfc18c9415c912f9d155881c133215df768a70"

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        # Higher score for passages mentioning "splicing"
        return [2.5 if "splicing" in p.lower() else -0.5 for p in passages]


class _FakeCursor:
    def __init__(self, conn: "_FakeConn") -> None:
        self._conn = conn
        self._results: list[tuple[Any, ...]] = []

    def __enter__(self) -> "_FakeCursor":
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        normalized = " ".join(sql.lower().split())
        self._conn.queries.append(normalized)
        self._results = []

        if normalized.startswith("select id, ingestion_status, chunk_count from public.documents"):
            key = params[:5]
            doc = self._conn.docs_by_key.get(key)
            if doc is not None:
                self._results = [(doc["id"], doc["status"], doc["chunk_count"])]
        elif normalized.startswith("insert into public.documents"):
            doc_id = self._conn.next_doc_id
            self._conn.next_doc_id += 1
            key = (params[2], params[5], params[6], params[7], params[8])
            doc = {"id": doc_id, "source_key": params[2], "title": params[4], "status": "processing", "chunk_count": 0}
            self._conn.docs_by_key[key] = doc
            self._conn.docs_by_id[doc_id] = doc
            self._results = [(doc_id,)]
        elif normalized.startswith("insert into public.document_chunks"):
            cid = self._conn.next_chunk_id
            self._conn.next_chunk_id += 1
            doc = self._conn.docs_by_id[params[0]]
            self._conn.chunks.append(
                {
                    "id": cid,
                    "document_id": params[0],
                    "source_key": doc["source_key"],
                    "title": doc["title"],
                    "section_title": params[2],
                    "page_start": params[3],
                    "page_end": params[4],
                    "text": params[5],
                    "metadata": json.loads(params[9]),
                }
            )
        elif normalized.startswith("update public.documents set ingestion_status = 'completed'"):
            doc = self._conn.docs_by_id[params[1]]
            doc["status"] = "completed"
            doc["chunk_count"] = params[0]
        elif "c.embedding <=>" in normalized:
            for c in self._conn.chunks:
                self._results.append(
                    (
                        c["id"],
                        c["document_id"],
                        c["source_key"],
                        c["title"],
                        c["section_title"],
                        c["page_start"],
                        c["page_end"],
                        c["text"],
                        c["metadata"],
                        0.82,
                    )
                )
        elif "websearch_to_tsquery" in normalized:
            for c in self._conn.chunks:
                if "splicing" in c["text"].lower():
                    self._results.append(
                        (
                            c["id"],
                            c["document_id"],
                            c["source_key"],
                            c["title"],
                            c["section_title"],
                            c["page_start"],
                            c["page_end"],
                            c["text"],
                            c["metadata"],
                            1.4,
                        )
                    )
        elif normalized.startswith("insert into public.retrieval_runs"):
            run_id = len(self._conn.runs) + 1
            self._conn.runs.append(params)
            self._results = [(run_id,)]
        elif normalized.startswith("insert into public.retrieval_results"):
            self._conn.run_results.append(params)

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._results[0] if self._results else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._results)


class _FakeConn:
    def __init__(self) -> None:
        self.docs_by_key: dict[tuple[Any, ...], dict[str, Any]] = {}
        self.docs_by_id: dict[int, dict[str, Any]] = {}
        self.chunks: list[dict[str, Any]] = []
        self.runs: list[tuple[Any, ...]] = []
        self.run_results: list[tuple[Any, ...]] = []
        self.queries: list[str] = []
        self.next_doc_id = 1
        self.next_chunk_id = 1

    def cursor(self) -> _FakeCursor:
        return _FakeCursor(self)

    def commit(self) -> None:
        return None

    def rollback(self) -> None:
        return None


def test_format_vector_literal_rejects_768_dim_dna_vector() -> None:
    with pytest.raises(ValueError, match="Never mix 768-dim"):
        format_vector_literal([0.1] * DNA_EMBEDDING_DIM)

    with pytest.raises(ValueError, match="NaN or infinite"):
        format_vector_literal([float("nan")] + [0.0] * (TEXT_EMBEDDING_DIM - 1))

    literal = format_vector_literal([0.0] * TEXT_EMBEDDING_DIM)
    assert literal.startswith("[") and literal.endswith("]")


def test_rrf_combines_ranks_and_keeps_scores_separate() -> None:
    dense = [RankedHit(chunk_id=10, score=0.90), RankedHit(chunk_id=20, score=0.80)]
    sparse = [RankedHit(chunk_id=20, score=1.50), RankedHit(chunk_id=30, score=0.70)]

    fused = reciprocal_rank_fusion(dense, sparse, rrf_k=60)
    # Chunk 20 appears in both lists, so it must rank first
    assert fused[0].chunk_id == 20
    assert fused[0].dense_rank == 2 and fused[0].dense_score == 0.80
    assert fused[0].sparse_rank == 1 and fused[0].sparse_score == 1.50
    assert fused[0].rrf_score == pytest.approx(1 / 62 + 1 / 61)
    assert fused[2].chunk_id == 30 and fused[2].dense_rank is None


def test_ingest_skips_duplicates_and_search_reuses_stored_vectors() -> None:
    conn = _FakeConn()
    store = PostgresRAGStore(conn)
    embedder = _FakeEmbedder()
    reranker = _FakeReranker()

    md = (
        "# Splicing Note\n"
        "DOI: 10.1000/test-splice\n\n"
        "## Abstract\n"
        "General background about DNA studies.\n\n"
        "## Results\n"
        "This change affects RNA splicing near the exon boundary.\n"
    ).encode("utf-8")
    parsed = parse_document_bytes(md, filename="splice.md")
    chunks = chunk_document(parsed)

    first = store.ingest_document(parsed, chunks, embedder)
    second = store.ingest_document(parsed, chunks, embedder)

    assert first.skipped_duplicate is False
    assert first.chunk_count == 3
    assert second.skipped_duplicate is True
    assert embedder.text_calls == 1  # Embedded only once!

    retriever = BioMindHybridRetriever(
        store=store,
        embedder=embedder,
        reranker=reranker,
        final_top_k=2,
    )
    docs = retriever.invoke("How does this affect splicing?")

    assert embedder.text_calls == 1  # Query time did NOT re-embed corpus
    assert embedder.query_calls == 1
    assert len(docs) == 2
    assert docs[0].metadata["section_title"] == "Results"
    assert docs[0].metadata["doi"] == "10.1000/test-splice"
    assert docs[0].metadata["rerank_score"] == 2.5
    assert docs[0].metadata["dense_score"] == 0.82
    assert docs[0].metadata["sparse_score"] == 1.4
    assert len(conn.runs) == 1
    assert len(conn.run_results) == 2
