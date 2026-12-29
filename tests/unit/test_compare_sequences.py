"""Unit tests for multi-sequence DNA comparison mode across all layers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from apps.api.app.main import create_app
from biomind.agents import build_biomind_graph, make_initial_state
from biomind.agents.nodes import WorkflowDependencies
from biomind.bioinformatics.alignment import (
    BlastHit,
    BlastSearchResult,
    compare_dna_sequences,
    reverse_complement,
)
from biomind.bioinformatics.sequence import (
    SequenceValidationError,
    parse_dna_sequence,
    parse_multi_fasta_sequences,
)
from biomind.schemas import CompareRequest, ResearchRequestAdapter


def test_parse_multi_fasta_and_single_guard() -> None:
    multi = ">spA gene1\nATGGCC\nATTGTA\n>spB gene1\nATGGCGATTGTA\n"
    entries = parse_multi_fasta_sequences(multi)
    assert len(entries) == 2
    assert entries[0].header == "spA gene1"
    assert entries[0].normalized_sequence == "ATGGCCATTGTA"
    assert entries[1].header == "spB gene1"
    assert entries[1].normalized_sequence == "ATGGCGATTGTA"

    # Single-sequence parser MUST continue rejecting multi-FASTA.
    with pytest.raises(SequenceValidationError):
        parse_dna_sequence(multi, sequence_format="auto")

    with pytest.raises(SequenceValidationError):
        parse_multi_fasta_sequences(">only_one\nACGTACGT")

    with pytest.raises(SequenceValidationError):
        parse_multi_fasta_sequences("ACGTACGT\n>second\nACGTACGT")

    with pytest.raises(SequenceValidationError):
        parse_multi_fasta_sequences(">a\nACGT\n>b\nACGZ")


def test_compare_identical_and_reverse_complement() -> None:
    res = compare_dna_sequences(
        [
            {"label": "Sample A", "sequence": ">hdrA\natgg ccatt\n"},
            {"label": "Sample B", "sequence": "ATGGCCATT", "sequence_format": "raw"},
        ]
    )
    assert res.all_identical is True
    assert res.any_identical_pair is True
    assert res.distinct_sequence_count == 1
    assert res.identical_groups == [["Sample A", "Sample B"]]
    assert res.pairwise[0].identity_pct == 100.0
    assert res.pairwise[0].total_differences == 0
    assert res.similarity_matrix == [[100.0, 100.0], [100.0, 100.0]]
    assert "100% identical" in res.summary_verdict

    seq = "ATGGCCATTGCA"
    rc_res = compare_dna_sequences(
        [
            {"label": "Forward", "sequence": seq},
            {"label": "RevComp", "sequence": reverse_complement(seq)},
        ]
    )
    assert rc_res.all_identical is False
    assert rc_res.any_reverse_complement_match is True
    assert "reverse complement" in rc_res.summary_verdict.lower()


def test_compare_substitution_and_indel_alignment() -> None:
    sub_res = compare_dna_sequences(
        [
            {"label": "Ref", "sequence": "ATGGCCATTGTA"},
            {"label": "Mut", "sequence": "ATGGCGATTGTA"},
        ]
    )
    p = sub_res.pairwise[0]
    assert p.alignment_method == "global_needleman_wunsch"
    assert p.mismatches == 1
    assert p.gaps == 0
    assert p.total_differences == 1
    assert p.differences[0].diff_type == "substitution"
    assert p.differences[0].pos_a == 6
    assert p.differences[0].base_a == "C"
    assert p.differences[0].base_b == "G"
    assert sub_res.conserved_columns_count == 11
    assert sub_res.variable_columns_count == 1

    indel_res = compare_dna_sequences(
        [
            {"label": "Short", "sequence": "ATGGCCATTGTA"},
            {"label": "Ins", "sequence": "ATGGCCTATTGTA"},
        ]
    )
    ip = indel_res.pairwise[0]
    assert ip.insertions_in_b == 1
    assert ip.deletions_in_b == 0
    assert ip.gaps == 1
    assert ip.length_diff == 1
    assert ip.differences[0].diff_type == "insertion"


def test_compare_three_sequences_groups_and_matrix() -> None:
    res = compare_dna_sequences(
        [
            {"label": "Human", "sequence": "ATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAG", "organism": "Homo sapiens"},
            {"label": "Human Dup", "sequence": "ATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAG", "organism": "Homo sapiens"},
            {"label": "Other", "sequence": "ATGGAGGAGCCGCAGTCAGATTTTAGCGTCAAG", "organism": "Mus musculus"},
        ]
    )
    assert res.sequence_count == 3
    assert res.all_identical is False
    assert res.any_identical_pair is True
    assert res.distinct_sequence_count == 2
    assert len(res.pairwise) == 3
    assert res.most_similar_pair is not None
    assert res.most_similar_pair["identity_pct"] == 100.0
    assert res.most_divergent_pair is not None
    assert res.most_divergent_pair["identity_pct"] < 100.0
    assert res.equal_length is True
    assert res.conserved_columns_count == 30
    assert res.variable_columns_count == 3
    assert len(res.similarity_matrix) == 3


def test_compare_large_dp_budget_fallbacks() -> None:
    eq_res = compare_dna_sequences(
        [
            {"label": "A", "sequence": "ATGC" * 10},
            {"label": "B", "sequence": "ATGC" * 9 + "ATGG"},
        ],
        max_dp_cells=50,
    )
    assert eq_res.pairwise[0].alignment_method == "positional_and_kmer"
    assert eq_res.pairwise[0].mismatches == 1

    uneq_res = compare_dna_sequences(
        [
            {"label": "A", "sequence": "ATGC" * 10},
            {"label": "B", "sequence": "ATGC" * 12},
        ],
        max_dp_cells=50,
    )
    assert uneq_res.pairwise[0].alignment_method == "kmer_jaccard"
    assert uneq_res.pairwise[0].kmer_jaccard_pct > 0.0


def test_compare_schema_validation() -> None:
    parsed = ResearchRequestAdapter.validate_python(
        {
            "input_type": "compare",
            "sequences": [
                {"label": "Dup", "sequence": ">h1\nATGGCCATT"},
                {"label": "Dup", "sequence": "ATGGCGATT"},
            ],
            "research_question": "Are these two DNA fragments the same?",
        }
    )
    assert isinstance(parsed, CompareRequest)
    assert [s.label for s in parsed.sequences] == ["Dup", "Dup (2)"]

    with pytest.raises(ValidationError):
        ResearchRequestAdapter.validate_python(
            {
                "input_type": "compare",
                "sequences": [{"label": "OnlyOne", "sequence": "ATGGCC"}],
                "research_question": "Need two",
            }
        )

    with pytest.raises(ValidationError):
        ResearchRequestAdapter.validate_python(
            {
                "input_type": "compare",
                "sequences": [
                    {"sequence": "ATGGC"},
                    {"sequence": "ATG12"},
                ],
                "research_question": "Bad base",
            }
        )


@dataclass
class _FakeEmb:
    model_id: str
    model_revision: str
    embedding_dim: int
    windows: list[Any]
    pooled_embedding: list[float]
    note: str = "Signal only."


class _FakeDnaEncoder:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def encode_sequence(self, seq: str, strand: str = "+") -> _FakeEmb:
        self.calls.append(seq)
        vec = [1.0, 0.0, 0.0] if seq.endswith("A") else [0.8, 0.6, 0.0]
        return _FakeEmb("zhihan1996/DNABERT-2-117M", "rev", 3, [object()], vec)


class _FakeBlast:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def search_sequence(self, seq: str) -> BlastSearchResult:
        self.calls.append(seq)
        hit = BlastHit(
            accession=f"ACC_{len(self.calls)}",
            title="Homo sapiens TP53 partial CDS",
            identity_pct=99.0,
            coverage_pct=100.0,
            evalue=1e-20,
            bit_score=100.0,
            strand="+",
            hit_from=1,
            hit_to=len(seq),
        )
        return BlastSearchResult(
            status="matched",
            database="nt",
            database_version="BLASTN 2.16",
            query_length=len(seq),
            hits=[hit],
            top_confident_hit=hit,
            note="Matched.",
        )


def test_langgraph_compare_workflow_deduplicates_blast_and_embeddings() -> None:
    fake_blast = _FakeBlast()
    fake_encoder = _FakeDnaEncoder()
    deps = WorkflowDependencies(
        dna_encoder=fake_encoder,
        blast_adapter=fake_blast,
        retriever=lambda q: [
            {
                "text": "TP53 exon sequence conservation across mammals.",
                "metadata": {"source_key": "paper1.pdf", "page_start": 1, "rerank_score": 0.9},
            }
        ],
    )
    graph = build_biomind_graph(deps)
    state = make_initial_state(
        "res-cmp-1",
        {
            "input_type": "compare",
            "sequences": [
                {"label": "Human A", "sequence": "ATGGAGGAGCCGCAGTCAGATCCTA", "organism": "Homo sapiens"},
                {"label": "Human Dup", "sequence": "ATGGAGGAGCCGCAGTCAGATCCTA", "organism": "Homo sapiens"},
                {"label": "Mouse", "sequence": "ATGGAGGAGCCGCAGTCAGATCGTC", "organism": "Mus musculus"},
            ],
            "research_question": "Compare these DNA sequences and summarize similarities and differences.",
        },
    )
    out = graph.invoke(state)
    report = out["final_report"]
    assert report["input_type"] == "compare"
    assert report["verification_passed"] is True
    assert report["comparison_data"] is not None
    assert report["comparison_data"]["distinct_sequence_count"] == 2
    assert len(fake_blast.calls) == 2  # Deduplicated by SHA-256!
    assert len(fake_encoder.calls) == 2  # Deduplicated by SHA-256!
    assert any("DNABERT-2 cosine similarity" in line for line in report["computed_results"])
    assert any("NCBI BLASTn" in line for line in report["database_annotated_facts"])
    assert report["comparison_data"]["pairwise"][0]["dnabert2_cosine_similarity"] == 1.0
    assert report["comparison_data"]["pairwise"][1]["dnabert2_cosine_similarity"] == 0.8


@dataclass
class _FakeCreated:
    job_id: str = "job-cmp-1"
    research_id: str = "res-cmp-1"
    status: str = "queued"


class _FakeJobStore:
    def __init__(self) -> None:
        self.created: list[dict[str, Any]] = []

    def create_research_job(self, **kwargs: Any) -> _FakeCreated:
        self.created.append(kwargs)
        return _FakeCreated()


def test_api_compare_endpoints() -> None:
    store = _FakeJobStore()
    queued: list[dict[str, Any]] = []
    app = create_app(job_store=store, queue_publisher=queued.append)
    client = TestClient(app)

    r1 = client.post(
        "/api/v1/research",
        json={
            "input_type": "compare",
            "sequences": [
                {"label": "A", "sequence": "ATGGCCATT"},
                {"label": "B", "sequence": "ATGGCGATT"},
            ],
            "research_question": "Compare A and B.",
        },
    )
    assert r1.status_code == 202
    assert queued[-1]["input_type"] == "compare"
    assert store.created[-1]["input_type"] == "compare"

    r2 = client.post(
        "/api/v1/sequences/compare",
        json={
            "multi_fasta": ">sp1\nATGGCCATT\n>sp2\nATGGCGATT\n",
            "research_question": "Compare sp1 and sp2.",
        },
    )
    assert r2.status_code == 202
    assert len(store.created[-1]["request_payload"]["sequences"]) == 2

    r_bad = client.post(
        "/api/v1/sequences/compare",
        json={"multi_fasta": ">only_one\nATGGCCATT"},
    )
    assert r_bad.status_code == 422
