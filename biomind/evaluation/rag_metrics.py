"""Pure-Python RAG evaluation metrics (Recall@K, Precision@K, MRR, nDCG@K, citation checks).

No model weights, no database, and no external APIs are required to import or test this module.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Mapping, Sequence

_BRACKET_CITATION_RE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


def _dedupe_preserve_order(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return result


def _validate_k(k: int) -> None:
    if k <= 0:
        raise ValueError(f"k must be a positive integer, got {k}.")


def recall_at_k(
    retrieved_ids: Sequence[str],
    relevant_ids: Sequence[str] | set[str],
    k: int,
) -> float:
    """Fraction of known relevant documents found in the top-k unique retrieved results."""
    _validate_k(k)
    relevant = set(relevant_ids)
    if not relevant:
        return 0.0
    top_k = _dedupe_preserve_order(retrieved_ids)[:k]
    hits = sum(1 for doc_id in top_k if doc_id in relevant)
    return hits / len(relevant)


def precision_at_k(
    retrieved_ids: Sequence[str],
    relevant_ids: Sequence[str] | set[str],
    k: int,
) -> float:
    """Fraction of the top-k unique retrieved slots that are relevant."""
    _validate_k(k)
    top_k = _dedupe_preserve_order(retrieved_ids)[:k]
    relevant = set(relevant_ids)
    hits = sum(1 for doc_id in top_k if doc_id in relevant)
    return hits / k


def mean_reciprocal_rank(
    retrieved_ids: Sequence[str],
    relevant_ids: Sequence[str] | set[str],
    k: int | None = None,
) -> float:
    """Reciprocal rank (1 / rank) of the first relevant result, or 0.0 if none found."""
    if k is not None:
        _validate_k(k)
    relevant = set(relevant_ids)
    if not relevant:
        return 0.0
    candidates = _dedupe_preserve_order(retrieved_ids)
    if k is not None:
        candidates = candidates[:k]
    for rank, doc_id in enumerate(candidates, start=1):
        if doc_id in relevant:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(
    retrieved_ids: Sequence[str],
    relevance: Sequence[str] | set[str] | Mapping[str, float],
    k: int,
) -> float:
    """Normalized Discounted Cumulative Gain at k (supports binary sets or graded dicts)."""
    _validate_k(k)
    if isinstance(relevance, Mapping):
        gains = {doc_id: float(score) for doc_id, score in relevance.items() if float(score) > 0}
    else:
        gains = {doc_id: 1.0 for doc_id in relevance}

    if not gains:
        return 0.0

    top_k = _dedupe_preserve_order(retrieved_ids)[:k]
    dcg = 0.0
    for rank, doc_id in enumerate(top_k, start=1):
        rel = gains.get(doc_id, 0.0)
        if rel > 0.0:
            dcg += (2.0**rel - 1.0) / math.log2(rank + 1)

    ideal_scores = sorted(gains.values(), reverse=True)[:k]
    idcg = sum(
        (2.0**rel - 1.0) / math.log2(rank + 1)
        for rank, rel in enumerate(ideal_scores, start=1)
    )
    if idcg == 0.0:
        return 0.0
    return dcg / idcg


@dataclass(frozen=True)
class CitationCheckResult:
    """Deterministic verification of cited source IDs against retrieved passages."""

    total_citations: int
    supported_citations: int
    unsupported_ids: list[str]
    correctness: float


def citation_correctness(
    cited_ids: Sequence[str],
    retrieved_ids: Sequence[str] | set[str],
) -> CitationCheckResult:
    """Measure how many cited IDs actually appeared in the retrieved evidence set."""
    unique_cited = _dedupe_preserve_order(cited_ids)
    allowed = set(retrieved_ids)
    if not unique_cited:
        return CitationCheckResult(
            total_citations=0,
            supported_citations=0,
            unsupported_ids=[],
            correctness=1.0,
        )
    unsupported = [cid for cid in unique_cited if cid not in allowed]
    supported = len(unique_cited) - len(unsupported)
    return CitationCheckResult(
        total_citations=len(unique_cited),
        supported_citations=supported,
        unsupported_ids=unsupported,
        correctness=supported / len(unique_cited),
    )


def extract_bracket_citations(text: str) -> list[int]:
    """Extract unique numeric bracket citations like [1] or [1, 3] from generated text."""
    seen: set[int] = set()
    indices: list[int] = []
    for match in _BRACKET_CITATION_RE.finditer(text or ""):
        for raw_num in match.group(1).split(","):
            num = int(raw_num.strip())
            if num not in seen:
                seen.add(num)
                indices.append(num)
    return indices


def verify_generated_citations(text: str, num_sources: int) -> CitationCheckResult:
    """Verify that every [i] citation emitted by an LLM maps to a real retrieved source 1..num_sources."""
    if num_sources < 0:
        raise ValueError("num_sources cannot be negative.")
    cited = [str(i) for i in extract_bracket_citations(text)]
    allowed = {str(i) for i in range(1, num_sources + 1)}
    return citation_correctness(cited, allowed)


@dataclass(frozen=True)
class RetrievalEvalCase:
    """One labeled query for retrieval evaluation."""

    query_id: str
    query: str
    retrieved_ids: list[str]
    relevant_ids: list[str]
    cited_ids: list[str] = field(default_factory=list)
    latency_ms: float | None = None


@dataclass(frozen=True)
class CaseEvaluation:
    query_id: str
    recall_at_k: float
    precision_at_k: float
    mrr: float
    ndcg_at_k: float
    citation_correctness: float
    unsupported_citations: list[str]
    latency_ms: float | None


def evaluate_retrieval_batch(
    cases: Sequence[RetrievalEvalCase],
    *,
    k: int = 5,
) -> dict[str, object]:
    """Compute per-case and macro-averaged retrieval & citation metrics."""
    _validate_k(k)
    if not cases:
        raise ValueError("Cannot evaluate an empty batch of retrieval cases.")

    per_case: list[CaseEvaluation] = []
    for case in cases:
        cit = citation_correctness(case.cited_ids, case.retrieved_ids[:k])
        per_case.append(
            CaseEvaluation(
                query_id=case.query_id,
                recall_at_k=recall_at_k(case.retrieved_ids, case.relevant_ids, k),
                precision_at_k=precision_at_k(case.retrieved_ids, case.relevant_ids, k),
                mrr=mean_reciprocal_rank(case.retrieved_ids, case.relevant_ids, k=k),
                ndcg_at_k=ndcg_at_k(case.retrieved_ids, case.relevant_ids, k),
                citation_correctness=cit.correctness,
                unsupported_citations=cit.unsupported_ids,
                latency_ms=case.latency_ms,
            )
        )

    n = len(per_case)
    latencies = [c.latency_ms for c in per_case if c.latency_ms is not None]
    summary: dict[str, object] = {
        "k": k,
        "num_cases": n,
        "macro_recall_at_k": round(sum(c.recall_at_k for c in per_case) / n, 4),
        "macro_precision_at_k": round(sum(c.precision_at_k for c in per_case) / n, 4),
        "macro_mrr": round(sum(c.mrr for c in per_case) / n, 4),
        "macro_ndcg_at_k": round(sum(c.ndcg_at_k for c in per_case) / n, 4),
        "macro_citation_correctness": round(
            sum(c.citation_correctness for c in per_case) / n, 4
        ),
        "total_unsupported_citations": sum(
            len(c.unsupported_citations) for c in per_case
        ),
        "avg_latency_ms": round(sum(latencies) / len(latencies), 2)
        if latencies
        else None,
        "cases": [
            {
                "query_id": c.query_id,
                "recall_at_k": round(c.recall_at_k, 4),
                "precision_at_k": round(c.precision_at_k, 4),
                "mrr": round(c.mrr, 4),
                "ndcg_at_k": round(c.ndcg_at_k, 4),
                "citation_correctness": round(c.citation_correctness, 4),
                "unsupported_citations": c.unsupported_citations,
                "latency_ms": c.latency_ms,
            }
            for c in per_case
        ],
    }
    return summary
