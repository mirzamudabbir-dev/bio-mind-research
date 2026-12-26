"""Repeatable RAG retrieval & citation evaluation CLI for BioMind.

Usage:
  # Offline fixture check (no DB or models required):
  .venv/bin/python scripts/evaluate_rag.py --fixture tests/fixtures/rag_eval_sample.json --k 5

  # Live hybrid search evaluation against PostgreSQL + pgvector + FTS:
  .venv/bin/python scripts/evaluate_rag.py --live --fixture tests/fixtures/rag_eval_domain.json --k 5

  # Live side-by-side comparison (Hybrid RRF alone vs Hybrid RRF + BGE-reranker-base):
  .venv/bin/python scripts/evaluate_rag.py --live --compare-reranker --fixture tests/fixtures/rag_eval_domain.json --k 5 --out docs/benchmarks/rag_eval_baseline.json

  # Optional real Qwen citation-grounding check on the first N in-corpus queries:
  .venv/bin/python scripts/evaluate_rag.py --live --compare-reranker --check-citations 3 --fixture tests/fixtures/rag_eval_domain.json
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

from biomind.evaluation import (  # noqa: E402
    RetrievalEvalCase,
    evaluate_retrieval_batch,
    verify_generated_citations,
)


def _load_cases(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        raise ValueError(f"Expected a non-empty JSON list in {path}.")
    return data


def _split_cases(raw_cases: list[dict]) -> tuple[list[dict], list[dict]]:
    in_corpus = [c for c in raw_cases if not c.get("out_of_corpus")]
    out_of_corpus = [c for c in raw_cases if c.get("out_of_corpus")]
    return in_corpus, out_of_corpus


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


def _evaluate_live_pass(
    store,
    embedder,
    raw_cases: list[dict],
    *,
    k: int,
    reranker=None,
) -> tuple[dict[str, object], list[dict]]:
    in_corpus, out_of_corpus = _split_cases(raw_cases)
    eval_cases: list[RetrievalEvalCase] = []
    cached_hits: list[dict] = []

    for item in in_corpus:
        started = time.perf_counter()
        query = str(item["query"])
        resp = store.hybrid_search(
            query,
            embedder,
            reranker=reranker,
            dense_top_k=max(10, k),
            sparse_top_k=max(10, k),
            final_top_k=k,
            include_shared_samples=True,
        )
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        retrieved_keys = [str(p.source_key or p.title or p.chunk_id) for p in resp.passages]
        eval_cases.append(
            RetrievalEvalCase(
                query_id=str(item["query_id"]),
                query=query,
                retrieved_ids=retrieved_keys,
                relevant_ids=list(item.get("relevant_ids", [])),
                cited_ids=list(item.get("cited_ids", [])),
                latency_ms=round(elapsed_ms, 2),
            )
        )
        cached_hits.append(
            {
                "query_id": str(item["query_id"]),
                "query": query,
                "passages": resp.passages,
            }
        )

    summary = evaluate_retrieval_batch(eval_cases, k=k)

    # Track out-of-corpus top rerank scores separately so abstention is measured honestly.
    ooc_results: list[dict[str, object]] = []
    for item in out_of_corpus:
        started = time.perf_counter()
        query = str(item["query"])
        resp = store.hybrid_search(
            query,
            embedder,
            reranker=reranker,
            dense_top_k=max(10, k),
            sparse_top_k=max(10, k),
            final_top_k=k,
            include_shared_samples=True,
        )
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        top_rerank = resp.passages[0].rerank_score if resp.passages else None
        top_rrf = resp.passages[0].rrf_score if resp.passages else None
        ooc_results.append(
            {
                "query_id": str(item["query_id"]),
                "top_source": resp.passages[0].source_key if resp.passages else None,
                "top_rrf_score": round(float(top_rrf), 4) if top_rrf is not None else None,
                "top_rerank_score": round(float(top_rerank), 4) if top_rerank is not None else None,
                "below_zero_threshold": (float(top_rerank) < 0.0) if top_rerank is not None else None,
                "latency_ms": round(elapsed_ms, 2),
            }
        )
    if ooc_results:
        summary["out_of_corpus_checks"] = ooc_results

    return summary, cached_hits


def _run_citation_checks(cached_hits: list[dict], limit: int) -> dict[str, object]:
    from biomind.models.llm import QwenTextGenerator

    llm = QwenTextGenerator()
    results: list[dict[str, object]] = []
    for item in cached_hits[:limit]:
        passages = item["passages"]
        if not passages:
            continue
        evidence_lines = [
            f"[{idx}] ({p.source_key}) {p.text[:260].strip()}"
            for idx, p in enumerate(passages, start=1)
        ]
        prompt = (
            "Answer the question concisely in 2 sentences using ONLY the numbered sources below. "
            "Cite sources with bracket numbers like [1] or [2]. Do not invent sources.\n\n"
            f"Question: {item['query']}\n\n"
            "Sources:\n" + "\n".join(evidence_lines)
        )
        started = time.perf_counter()
        gen = llm.generate(prompt, max_new_tokens=140)
        elapsed_ms = (time.perf_counter() - started) * 1000.0
        check = verify_generated_citations(gen.text, num_sources=len(passages))
        results.append(
            {
                "query_id": item["query_id"],
                "num_sources": len(passages),
                "total_citations": check.total_citations,
                "supported_citations": check.supported_citations,
                "unsupported_ids": check.unsupported_ids,
                "correctness": round(check.correctness, 4),
                "latency_ms": round(elapsed_ms, 2),
                "answer_preview": gen.text[:240],
            }
        )

    avg_corr = (
        round(sum(float(r["correctness"]) for r in results) / len(results), 4)
        if results
        else None
    )
    return {
        "num_checked": len(results),
        "macro_generated_citation_correctness": avg_corr,
        "total_unsupported_citations": sum(len(r["unsupported_ids"]) for r in results),
        "checks": results,
    }


def _run_live(
    raw_cases: list[dict],
    k: int,
    *,
    compare_reranker: bool,
    check_citations: int,
) -> dict[str, object]:
    import os

    import psycopg

    from biomind.env import load_dotenv
    from biomind.rag.embeddings.bge import BgeTextEmbedder
    from biomind.rag.reranking.bge_reranker import BgeReranker
    from biomind.rag.retrieval.postgres_store import PostgresRAGStore

    load_dotenv(ROOT / ".env")
    db_url = os.environ.get("DATABASE_URL")
    if not db_url:
        raise RuntimeError("DATABASE_URL is required for --live evaluation.")

    embedder = BgeTextEmbedder()
    with psycopg.connect(db_url, connect_timeout=20) as conn:
        store = PostgresRAGStore(conn)

        if not compare_reranker:
            summary, cached = _evaluate_live_pass(store, embedder, raw_cases, k=k, reranker=None)
            if check_citations > 0:
                summary["llm_citation_verification"] = _run_citation_checks(cached, check_citations)
            return summary

        reranker = BgeReranker()
        rrf_only, _ = _evaluate_live_pass(store, embedder, raw_cases, k=k, reranker=None)
        reranked, cached_rr = _evaluate_live_pass(store, embedder, raw_cases, k=k, reranker=reranker)

        report: dict[str, object] = {
            "mode": "live_reranker_comparison",
            "k": k,
            "num_in_corpus_cases": rrf_only["num_cases"],
            "hybrid_rrf_only": rrf_only,
            "hybrid_rrf_plus_reranker": reranked,
            "delta_reranker_minus_rrf": {
                "recall_at_k": round(
                    float(reranked["macro_recall_at_k"]) - float(rrf_only["macro_recall_at_k"]), 4
                ),
                "precision_at_k": round(
                    float(reranked["macro_precision_at_k"]) - float(rrf_only["macro_precision_at_k"]), 4
                ),
                "mrr": round(float(reranked["macro_mrr"]) - float(rrf_only["macro_mrr"]), 4),
                "ndcg_at_k": round(
                    float(reranked["macro_ndcg_at_k"]) - float(rrf_only["macro_ndcg_at_k"]), 4
                ),
            },
        }
        if check_citations > 0:
            report["llm_citation_verification"] = _run_citation_checks(cached_rr, check_citations)
        return report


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
        "--compare-reranker",
        action="store_true",
        help="With --live, compare Hybrid RRF alone vs Hybrid RRF + BGE-reranker-base.",
    )
    parser.add_argument(
        "--check-citations",
        type=int,
        default=0,
        help="With --live, run Qwen3-0.6B on the first N queries and verify [i] bracket citations.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Optional path to write JSON evaluation summary.",
    )
    args = parser.parse_args()

    raw_cases = _load_cases(args.fixture)
    report = (
        _run_live(
            raw_cases,
            args.k,
            compare_reranker=args.compare_reranker,
            check_citations=args.check_citations,
        )
        if args.live
        else _run_offline(raw_cases, args.k)
    )
    text = json.dumps(report, indent=2)
    print(text)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
