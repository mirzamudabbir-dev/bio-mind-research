"""Real-model end-to-end Phase 2 test on the three local sample PDFs.

Uses real pymupdf parsing, real section-aware chunking, real BGE-small-en-v1.5
embeddings (384-dim), real Python RRF, real BGE-reranker-base scoring, and a
lightweight in-memory stand-in for Postgres (so it runs without live .env secrets).

Run explicitly with:
    HF_HUB_OFFLINE=1 .venv/bin/python -m pytest tests/pipeline/test_rag_sample_pdfs.py -m slow -v
"""

import json
import math
from pathlib import Path
from typing import Any

import pytest

from biomind.models.config import TEXT_EMBEDDING_DIM
from biomind.rag.embeddings import BgeTextEmbedder
from biomind.rag.ingestion import ingest_file_to_rag
from biomind.rag.reranking import BgeReranker
from biomind.rag.retrieval import BioMindHybridRetriever, PostgresRAGStore


def _parse_vec(literal: str) -> list[float]:
    return [float(x) for x in literal.strip("[]").split(",")]


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


class _InMemoryPgCursor:
    def __init__(self, conn: "_InMemoryPgConn") -> None:
        self._conn = conn
        self._rows: list[tuple[Any, ...]] = []

    def __enter__(self) -> "_InMemoryPgCursor":
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        norm = " ".join(sql.lower().split())
        self._rows = []

        if norm.startswith("select id, ingestion_status, chunk_count from public.documents"):
            doc = self._conn.docs_by_key.get(params[:5])
            if doc:
                self._rows = [(doc["id"], doc["status"], doc["chunk_count"])]
        elif norm.startswith("insert into public.documents"):
            doc_id = len(self._conn.docs_by_id) + 1
            key = (params[2], params[5], params[6], params[7], params[8])
            doc = {
                "id": doc_id,
                "source_key": params[2],
                "title": params[4],
                "status": "processing",
                "chunk_count": 0,
            }
            self._conn.docs_by_key[key] = doc
            self._conn.docs_by_id[doc_id] = doc
            self._rows = [(doc_id,)]
        elif norm.startswith("insert into public.document_chunks"):
            cid = len(self._conn.chunks) + 1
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
                    "vector": _parse_vec(params[6]),
                    "model": params[7],
                    "revision": params[8],
                    "metadata": json.loads(params[9]),
                }
            )
        elif norm.startswith("update public.documents set ingestion_status = 'completed'"):
            doc = self._conn.docs_by_id[params[1]]
            doc["status"] = "completed"
            doc["chunk_count"] = params[0]
        elif "c.embedding <=>" in norm:
            qvec = _parse_vec(params[0])
            model_id, revision, limit = params[1], params[2], int(params[-1])
            scored = []
            for c in self._conn.chunks:
                if c["model"] == model_id and c["revision"] == revision:
                    sim = _cosine(qvec, c["vector"])
                    scored.append((sim, c))
            scored.sort(key=lambda item: -item[0])
            for sim, c in scored[:limit]:
                self._rows.append(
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
                        sim,
                    )
                )
        elif "websearch_to_tsquery" in norm:
            terms = [t.strip("?.!,;:") for t in params[0].lower().split() if len(t) > 2]
            limit = int(params[-1])
            scored = []
            for c in self._conn.chunks:
                haystack = f"{c['section_title'] or ''} {c['text']}".lower()
                hits = sum(haystack.count(t) for t in terms)
                if hits > 0:
                    scored.append((float(hits), c))
            scored.sort(key=lambda item: -item[0])
            for score, c in scored[:limit]:
                self._rows.append(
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
                        score,
                    )
                )
        elif norm.startswith("insert into public.retrieval_runs"):
            run_id = len(self._conn.runs) + 1
            self._conn.runs.append(params)
            self._rows = [(run_id,)]
        elif norm.startswith("insert into public.retrieval_results"):
            self._conn.run_results.append(params)

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)


class _InMemoryPgConn:
    def __init__(self) -> None:
        self.docs_by_key: dict[tuple[Any, ...], dict[str, Any]] = {}
        self.docs_by_id: dict[int, dict[str, Any]] = {}
        self.chunks: list[dict[str, Any]] = []
        self.runs: list[tuple[Any, ...]] = []
        self.run_results: list[tuple[Any, ...]] = []

    def cursor(self) -> _InMemoryPgCursor:
        return _InMemoryPgCursor(self)

    def commit(self) -> None:
        return None

    def rollback(self) -> None:
        return None


class _CountingEmbedder(BgeTextEmbedder):
    def __init__(self) -> None:
        super().__init__()
        self.embed_texts_calls = 0
        self.embed_query_calls = 0

    def embed_texts(self, texts):
        self.embed_texts_calls += 1
        return super().embed_texts(texts)

    def embed_query(self, query):
        self.embed_query_calls += 1
        return super().embed_query(query)


@pytest.mark.slow
def test_phase2_sample_pdfs_end_to_end() -> None:
    pdf_paths = sorted(Path("data/research_docs").glob("*.pdf"))
    assert len(pdf_paths) == 3

    conn = _InMemoryPgConn()
    store = PostgresRAGStore(conn)
    embedder = _CountingEmbedder()
    reranker = BgeReranker()

    # First pass: parse, chunk, embed, and store all 3 PDFs once
    first_results = [
        ingest_file_to_rag(path, store=store, embedder=embedder) for path in pdf_paths
    ]
    assert all(r.skipped_duplicate is False for r in first_results)
    assert sum(r.chunk_count for r in first_results) == len(conn.chunks)
    assert all(len(c["vector"]) == TEXT_EMBEDDING_DIM for c in conn.chunks)
    calls_after_ingest = embedder.embed_texts_calls
    assert calls_after_ingest == 3

    # Second pass: all 3 PDFs must be skipped without re-embedding
    second_results = [
        ingest_file_to_rag(path, store=store, embedder=embedder) for path in pdf_paths
    ]
    assert all(r.skipped_duplicate is True for r in second_results)
    assert embedder.embed_texts_calls == calls_after_ingest

    # Query time: embeds ONLY the question and returns cited, reranked passages
    retriever = BioMindHybridRetriever(
        store=store,
        embedder=embedder,
        reranker=reranker,
        dense_top_k=10,
        sparse_top_k=10,
        final_top_k=5,
    )
    docs = retriever.invoke("What is next-generation sequencing used for in disease diagnosis?")
    assert embedder.embed_query_calls == 1
    assert embedder.embed_texts_calls == calls_after_ingest + 1  # only the 1 query call
    assert len(docs) == 5
    for doc in docs:
        assert doc.metadata["source_key"] in {"paper1.pdf", "paper2.pdf", "paper3.pdf"}
        assert doc.metadata["page_start"] is not None
        assert doc.metadata["rrf_score"] > 0
        assert doc.metadata["rerank_score"] is not None
    assert len(conn.runs) == 1
    assert len(conn.run_results) == 5
