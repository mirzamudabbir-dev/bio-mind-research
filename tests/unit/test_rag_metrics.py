"""Unit tests for Phase 7 RAG evaluation metrics and architecture guards."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from biomind.evaluation import (
    RetrievalEvalCase,
    citation_correctness,
    evaluate_retrieval_batch,
    extract_bracket_citations,
    mean_reciprocal_rank,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    verify_generated_citations,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_recall_and_precision_at_k() -> None:
    retrieved = ["a", "b", "c", "a", "d"]
    relevant = {"b", "d", "e"}

    assert recall_at_k(retrieved, relevant, k=3) == pytest.approx(1 / 3)
    assert recall_at_k(retrieved, relevant, k=4) == pytest.approx(2 / 3)
    assert precision_at_k(retrieved, relevant, k=2) == pytest.approx(0.5)
    assert precision_at_k(retrieved, relevant, k=4) == pytest.approx(0.5)
    assert recall_at_k(retrieved, set(), k=3) == 0.0


def test_mean_reciprocal_rank() -> None:
    retrieved = ["x", "y", "z"]
    assert mean_reciprocal_rank(retrieved, {"x"}) == pytest.approx(1.0)
    assert mean_reciprocal_rank(retrieved, {"y"}) == pytest.approx(0.5)
    assert mean_reciprocal_rank(retrieved, {"z"}, k=2) == 0.0
    assert mean_reciprocal_rank(retrieved, {"z"}, k=3) == pytest.approx(1 / 3)
    assert mean_reciprocal_rank([], {"x"}) == 0.0


def test_ndcg_at_k_binary_and_graded() -> None:
    assert ndcg_at_k(["a", "b"], {"a", "b"}, k=2) == pytest.approx(1.0)
    # Graded: ideal is [3, 1], actual retrieved is [1, 3]
    actual_dcg = (2**1 - 1) / math.log2(2) + (2**3 - 1) / math.log2(3)
    ideal_dcg = (2**3 - 1) / math.log2(2) + (2**1 - 1) / math.log2(3)
    assert ndcg_at_k(["low", "high"], {"high": 3, "low": 1}, k=2) == pytest.approx(
        actual_dcg / ideal_dcg
    )
    assert ndcg_at_k(["a"], {}, k=3) == 0.0


def test_citation_correctness_flags_unsupported_ids() -> None:
    ok = citation_correctness(["doc1", "doc2"], ["doc1", "doc2", "doc3"])
    assert ok.correctness == pytest.approx(1.0)
    assert ok.unsupported_ids == []

    bad = citation_correctness(["doc1", "made_up", "made_up"], ["doc1", "doc2"])
    assert bad.total_citations == 2
    assert bad.supported_citations == 1
    assert bad.unsupported_ids == ["made_up"]
    assert bad.correctness == pytest.approx(0.5)

    empty = citation_correctness([], ["doc1"])
    assert empty.correctness == pytest.approx(1.0)


def test_evaluate_retrieval_batch_and_validation() -> None:
    cases = [
        RetrievalEvalCase(
            query_id="q1",
            query="first",
            retrieved_ids=["a", "b"],
            relevant_ids=["a"],
            cited_ids=["a"],
            latency_ms=100.0,
        ),
        RetrievalEvalCase(
            query_id="q2",
            query="second",
            retrieved_ids=["c", "d"],
            relevant_ids=["d"],
            cited_ids=["d", "hallucinated"],
            latency_ms=200.0,
        ),
    ]
    summary = evaluate_retrieval_batch(cases, k=2)
    assert summary["num_cases"] == 2
    assert summary["macro_recall_at_k"] == pytest.approx(1.0)
    assert summary["macro_mrr"] == pytest.approx(0.75)
    assert summary["macro_citation_correctness"] == pytest.approx(0.75)
    assert summary["total_unsupported_citations"] == 1
    assert summary["avg_latency_ms"] == pytest.approx(150.0)

    with pytest.raises(ValueError):
        recall_at_k(["a"], {"a"}, k=0)
    with pytest.raises(ValueError):
        evaluate_retrieval_batch([], k=3)


def test_no_redis_or_celery_in_docker_or_ci_configs() -> None:
    files_to_check = [
        REPO_ROOT / "docker" / "Dockerfile.api",
        REPO_ROOT / "docker" / "Dockerfile.worker",
        REPO_ROOT / "docker" / "docker-compose.yml",
        REPO_ROOT / ".github" / "workflows" / "ci.yml",
    ]
    for path in files_to_check:
        text = path.read_text(encoding="utf-8").lower()
        # Allow explanatory comments saying "no redis"/"no celery", reject service/image/pkg uses.
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("#") or "forbidden" in stripped:
                continue
            if "grep -ie" in stripped or "guard against redis or celery" in stripped:
                continue
            assert "redis" not in stripped, f"Unexpected redis reference in {path}: {line}"
            assert "celery" not in stripped, f"Unexpected celery reference in {path}: {line}"


def test_extract_and_verify_generated_citations() -> None:
    text = "Sanger sequencing is less toxic [1], while SMRT uses ZMW chips [2, 3]. Also see [1]."
    assert extract_bracket_citations(text) == [1, 2, 3]

    ok = verify_generated_citations(text, num_sources=5)
    assert ok.total_citations == 3
    assert ok.supported_citations == 3
    assert ok.unsupported_ids == []
    assert ok.correctness == pytest.approx(1.0)

    bad = verify_generated_citations("Claim [1] and invented claim [9].", num_sources=3)
    assert bad.total_citations == 2
    assert bad.supported_citations == 1
    assert bad.unsupported_ids == ["9"]
    assert bad.correctness == pytest.approx(0.5)


def test_domain_rag_eval_fixture_is_well_formed() -> None:
    import json

    fixture = REPO_ROOT / "tests" / "fixtures" / "rag_eval_domain.json"
    cases = json.loads(fixture.read_text(encoding="utf-8"))
    assert len(cases) >= 16
    in_corpus = [c for c in cases if not c.get("out_of_corpus")]
    ooc = [c for c in cases if c.get("out_of_corpus")]
    assert len(in_corpus) == 16
    assert len(ooc) >= 2
    sources = {src for c in in_corpus for src in c["relevant_ids"]}
    assert {"paper1.pdf", "paper2.pdf", "paper3.pdf", "Genomic_Data_101.pdf"}.issubset(sources)
