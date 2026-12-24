"""Repeatable RAG retrieval evaluation CLI for BioMind.

Usage:
  # Offline fixture check (no DB or models required):
  .venv/bin/python scripts/evaluate_rag.py --fixture tests/fixtures/rag_eval_sample.json --k 5

  # Live evaluation against PostgreSQL + pgvector + FTS + RRF:
  .venv/bin/python scripts/evaluate_rag.py --live --fixture tests/fixtures/rag_eval_sample.json --k 5
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from biomind.evaluation import RetrievalEvalCase, evaluate_retrieval_batch  # noqa: E402


def _load_cases(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        raise ValueError(f"Expected a non-empty JSON list in {path}.")
    return data


def _run_offline(raw_cases: list[dict], k: int) -> dict[str, object]:
    cases = [
        RetrievalEvalCase(
            query_id=str(item["query_id"]),
            query=str(item["query"]),
            retrieved_ids=list(item.get("retrieved_ids", [])),
            relevant_ids=list(item.get("relevant_ids", [])),
            cited_ids=list(item.get("cited_ids", [])),
            latency_ms=item.get("latency_ms"),
        )
        for item in raw_cases
    ]
    return evaluate_retrieval_batch(cases, k=k)


def _run_live(raw_cases: list[dict], k: int) -> dict[str, object]:
    import os

    import psycopg

    from biomind.env import load_dotenv
    from biomind.rag.embeddings.bge import BgeTextEmbedder
    from biomind.rag.retrieval.postgres_store import PostgresRAGStore

    load_dotenv(ROOT / ".env")
    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        raise RuntimeError("DATABASE_URL is required for --live evaluation.")

    embedder = BgeTextEmbedder()
    cases: list[RetrievalEvalCase] = []
    with psycopg.connect(db_url, connect_timeout=20) as conn:
        store = PostgresRAGStore(conn)
        for item in raw_cases:
            started = time.perf_counter()
            query = str(item["query"])
            resp = store.hybrid_search(
                query,
                embedder,
                dense_top_k=max(10, k),
                sparse_top_k=max(10, k),
                final_top_k=k,
                include_shared_samples=True,
            )
            elapsed_ms = (time.perf_counter() - started) * 1000.0
            # Match against source_key (filename) so fixture labels stay human-readable.
            retrieved_keys = [
                str(p.source_key or p.title or p.chunk_id) for p in resp.passages
            ]
            cases.append(
                RetrievalEvalCase(
                    query_id=str(item["query_id"]),
                    query=query,
                    retrieved_ids=retrieved_keys,
                    relevant_ids=list(item.get("relevant_ids", [])),
                    cited_ids=list(item.get("cited_ids", [])),
                    latency_ms=round(elapsed_ms, 2),
                )
            )
    return evaluate_retrieval_batch(cases, k=k)


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate BioMind RAG retrieval quality.")
    parser.add_argument(
        "--fixture",
        type=Path,
        default=ROOT / "tests" / "fixtures" / "rag_eval_sample.json",
        help="Path to labeled JSON evaluation cases.",
    )
    parser.add_argument("--k", type=int, default=5, help="Top-K cutoff for metrics.")
    parser.add_argument(
        "--live",
        action="store_true",
        help="Run queries against live PostgreSQL + pgvector + FTS instead of fixture retrieved_ids.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional path to write JSON evaluation summary.",
    )
    args = parser.parse_args()

    raw_cases = _load_cases(args.fixture)
    report = _run_live(raw_cases, args.k) if args.live else _run_offline(raw_cases, args.k)
    text = json.dumps(report, indent=2)
    print(text)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
