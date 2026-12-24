"""Pure Python Reciprocal Rank Fusion (RRF) for hybrid dense + sparse retrieval.

Keeps dense (meaning search) and sparse (exact word search) ranks and scores
separate from the combined RRF score so downstream reporting stays transparent.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class RankedHit:
    """One ranked candidate from either dense (pgvector) or sparse (Postgres FTS)."""

    chunk_id: int
    score: float


@dataclass(frozen=True)
class FusedCandidate:
    """Combined candidate preserving both original rankings and scores."""

    chunk_id: int
    dense_rank: int | None
    dense_score: float | None
    sparse_rank: int | None
    sparse_score: float | None
    rrf_score: float


def reciprocal_rank_fusion(
    dense_hits: Sequence[RankedHit],
    sparse_hits: Sequence[RankedHit],
    *,
    rrf_k: int = 60,
    limit: int | None = None,
) -> list[FusedCandidate]:
    """Merge dense and sparse rankings using RRF: sum(1 / (rrf_k + rank))."""
    if rrf_k < 1:
        raise ValueError("rrf_k must be at least 1.")

    merged: dict[int, dict[str, int | float | None]] = {}

    for rank, hit in enumerate(dense_hits, start=1):
        entry = merged.setdefault(
            hit.chunk_id,
            {
                "dense_rank": None,
                "dense_score": None,
                "sparse_rank": None,
                "sparse_score": None,
                "rrf_score": 0.0,
            },
        )
        if entry["dense_rank"] is None:
            entry["dense_rank"] = rank
            entry["dense_score"] = float(hit.score)
            entry["rrf_score"] = float(entry["rrf_score"]) + (1.0 / (rrf_k + rank))

    for rank, hit in enumerate(sparse_hits, start=1):
        entry = merged.setdefault(
            hit.chunk_id,
            {
                "dense_rank": None,
                "dense_score": None,
                "sparse_rank": None,
                "sparse_score": None,
                "rrf_score": 0.0,
            },
        )
        if entry["sparse_rank"] is None:
            entry["sparse_rank"] = rank
            entry["sparse_score"] = float(hit.score)
            entry["rrf_score"] = float(entry["rrf_score"]) + (1.0 / (rrf_k + rank))

    fused = [
        FusedCandidate(
            chunk_id=chunk_id,
            dense_rank=values["dense_rank"],  # type: ignore[arg-type]
            dense_score=values["dense_score"],  # type: ignore[arg-type]
            sparse_rank=values["sparse_rank"],  # type: ignore[arg-type]
            sparse_score=values["sparse_score"],  # type: ignore[arg-type]
            rrf_score=float(values["rrf_score"] or 0.0),
        )
        for chunk_id, values in merged.items()
    ]
    fused.sort(key=lambda item: (-item.rrf_score, item.chunk_id))
    return fused[:limit] if limit is not None else fused
