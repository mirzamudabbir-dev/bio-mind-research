"""Offline end-to-end tests for BioMind's LangGraph workflow (Phase 4)."""

from pathlib import Path
from typing import Any

import pytest
from langchain_core.documents import Document
from langgraph.checkpoint.memory import InMemorySaver

from biomind.agents import build_biomind_graph, create_postgres_checkpointer, make_initial_state
from biomind.agents.nodes import WorkflowDependencies
from biomind.bioinformatics.alignment import BlastHit, BlastSearchResult
from biomind.bioinformatics.errors import ExternalServiceTimeoutError
from biomind.bioinformatics.variants import (
    ColocatedRecord,
    TranscriptConsequence,
    VariantAnnotationResult,
)
from biomind.models.dna import DnaEmbeddingResult, DnaWindow
from biomind.models.llm import GenerationResult


class _FakeDnaEncoder:
    def __init__(self) -> None:
        self.calls = 0

    def encode_sequence(self, seq: str, *, strand: str = "+") -> DnaEmbeddingResult:
        self.calls += 1
        return DnaEmbeddingResult(
            model_id="zhihan1996/DNABERT-2-117M",
            model_revision="7bce263b15377fc15361f52cfab88f8b586abda0",
            device="cpu",
            dtype_name="float32",
            sequence_length=len(seq),
            sequence_checksum="abc123",
            embedding_dim=768,
            pooled_embedding=[0.0] * 768,
            window_embeddings=[[0.0] * 768],
            windows=[DnaWindow(0, 1, len(seq), seq, 5, strand)],
        )


class _FakeBlast:
    def __init__(self, status: str = "matched") -> None:
        self.status = status

    def search_sequence(self, seq: str) -> BlastSearchResult:
        if self.status == "matched":
            hit = BlastHit("NM_000546", "Homo sapiens TP53", 99.5, 100.0, 1e-40, 190.0, "+", 1, 50)
            return BlastSearchResult("matched", "nt", "2.15", len(seq), [hit], hit, "R1", note="Matched.")
        return BlastSearchResult(
            "no_confident_match",
            "nt",
            "2.15",
            len(seq),
            [],
            None,
            "R2",
            note="No confident match found; do not assume a gene.",
        )


class _FakeVariantAdapter:
    def __init__(self, *, conflict: bool = False, timeout: bool = False) -> None:
        self.conflict = conflict
        self.timeout = timeout
        self.calls = 0

    def _result(self, ident: str, assembly: str) -> VariantAnnotationResult:
        self.calls += 1
        if self.timeout:
            raise ExternalServiceTimeoutError("Ensembl", "Simulated timeout.")
        labels = ("pathogenic", "benign") if self.conflict else ("uncertain_significance",)
        return VariantAnnotationResult(
            status="annotated",
            input_identifier=ident,
            source_name="Ensembl VEP",
            source_url="https://rest.ensembl.org/vep/example",
            genome_assembly=assembly,
            chromosome="17",
            start_position=7674220,
            end_position=7674220,
            allele_string="C/T",
            most_severe_consequence="missense_variant",
            transcript_consequences=[
                TranscriptConsequence(
                    "TP53", "ENSG00000141510", "ENST00000269305", ("missense_variant",),
                    "MODERATE", "protein_coding", "c.743G>A", "p.Arg248Gln", "R/Q",
                )
            ],
            colocated_records=[ColocatedRecord("rs121912651", labels, 0.0001)],
            has_conflicting_clinical_records=self.conflict,
            note="Annotated from Ensembl VEP.",
        )

    def annotate_rsid(self, rsid: str, *, genome_assembly: str = "GRCh38") -> VariantAnnotationResult:
        return self._result(rsid, genome_assembly)

    def annotate_hgvs(self, hgvs: str, *, genome_assembly: str) -> VariantAnnotationResult:
        return self._result(hgvs, genome_assembly)

    def annotate_genomic_coordinate(self, *, chromosome, position, reference_allele, alternate_allele, genome_assembly) -> VariantAnnotationResult:
        return self._result(f"{chromosome}:{position}:{reference_allele}>{alternate_allele}", genome_assembly)


class _FakeRetriever:
    def __init__(self, docs: list[Document]) -> None:
        self.docs = docs

    def invoke(self, query: str) -> list[Document]:
        return list(self.docs)


class _FakeLlm:
    def __init__(self, text: str = "Grounded plain-language summary.", *, truncated: bool = False) -> None:
        self.text = text
        self.truncated = truncated
        self.model_id = "Qwen/Qwen3-0.6B"
        self.revision = "c1899de289a04d12100db370d81485cdf75e47ca"

    def generate(self, prompt: str, *, max_new_tokens: int = 320, system_prompt: str | None = None) -> GenerationResult:
        return GenerationResult(
            text=self.text,
            model_id=self.model_id,
            model_revision=self.revision,
            device="cpu",
            dtype_name="float16",
            generated_tokens=max_new_tokens if self.truncated else 20,
            max_new_tokens=max_new_tokens,
            is_truncated=self.truncated,
        )


def _sample_doc(*, rerank_score: float = 1.8) -> Document:
    return Document(
        page_content="TP53 encodes a tumor suppressor protein involved in DNA repair.",
        metadata={
            "chunk_id": 1,
            "source_key": "tp53_review.pdf",
            "section_title": "Abstract",
            "page_start": 1,
            "rerank_score": rerank_score,
            "rrf_score": 0.032,
        },
    )


def test_sequence_workflow_end_to_end_and_checkpoint() -> None:
    dna = _FakeDnaEncoder()
    deps = WorkflowDependencies(
        dna_encoder=dna,
        blast_adapter=_FakeBlast("matched"),
        retriever=_FakeRetriever([_sample_doc()]),
        llm=_FakeLlm(),
    )
    saver = InMemorySaver()
    app = build_biomind_graph(deps, checkpointer=saver)

    out = app.invoke(
        make_initial_state(
            "BIO-SEQ-1",
            {
                "input_type": "sequence",
                "sequence": "ATGGAGGAGCCGCAGTCAGA",
                "sequence_format": "raw",
                "research_question": "What region does this sequence match?",
            },
        ),
        config={"configurable": {"thread_id": "BIO-SEQ-1"}},
    )
    report = out["final_report"]
    assert dna.calls == 1
    assert report["input_type"] == "sequence"
    assert report["verification_passed"] is True
    assert any("NM_000546" in fact for fact in report["database_annotated_facts"])
    assert any("768-dim" in comp for comp in report["computed_results"])
    assert len(report["citations"]) == 1
    assert report["is_partial"] is False
    # Checkpointer persisted state without Redis
    saved = app.get_state(config={"configurable": {"thread_id": "BIO-SEQ-1"}})
    assert saved.values["research_id"] == "BIO-SEQ-1"


def test_sequence_no_confident_match_reports_uncertainty() -> None:
    deps = WorkflowDependencies(
        dna_encoder=_FakeDnaEncoder(),
        blast_adapter=_FakeBlast("no_confident_match"),
        retriever=_FakeRetriever([]),
        llm=_FakeLlm(),
    )
    app = build_biomind_graph(deps)
    out = app.invoke(
        make_initial_state(
            "BIO-SEQ-2",
            {
                "input_type": "sequence",
                "sequence": "ACGTACGTACGTACGT",
                "research_question": "What gene is this?",
            },
        )
    )
    checks = {c["check_name"]: c for c in out["verification_results"]}
    assert checks["sequence_identification"]["passed"] is False
    assert checks["literature_coverage"]["passed"] is False
    assert any("No confident match" in w for w in out["final_report"]["uncertainty_and_limitations"])


def test_variant_workflow_flags_conflicts_and_handles_timeout() -> None:
    deps = WorkflowDependencies(
        variant_adapter=_FakeVariantAdapter(conflict=True),
        retriever=_FakeRetriever([_sample_doc()]),
        llm=_FakeLlm(),
    )
    app = build_biomind_graph(deps)
    out = app.invoke(
        make_initial_state(
            "BIO-VAR-1",
            {
                "input_type": "variant",
                "variant": {
                    "representation": "genomic",
                    "organism": "Homo sapiens",
                    "genome_assembly": "GRCh38",
                    "chromosome": "17",
                    "position": 7674220,
                    "reference_allele": "C",
                    "alternate_allele": "T",
                },
                "research_question": "What evidence exists for this variant?",
            },
        )
    )
    checks = {c["check_name"]: c for c in out["verification_results"]}
    assert checks["clinical_conflict_check"]["passed"] is False
    assert any("Conflicting clinical" in w for w in out["final_report"]["uncertainty_and_limitations"])

    # Ensembl timeout recorded cleanly as retryable external error
    timeout_app = build_biomind_graph(
        WorkflowDependencies(
            variant_adapter=_FakeVariantAdapter(timeout=True),
            retriever=_FakeRetriever([]),
            llm=_FakeLlm(),
        )
    )
    t_out = timeout_app.invoke(
        make_initial_state(
            "BIO-VAR-2",
            {
                "input_type": "variant",
                "variant": {"representation": "rsid", "rsid": "rs121912651", "genome_assembly": "GRCh38"},
                "research_question": "Check timeout handling.",
            },
        )
    )
    assert t_out["errors"][0]["retryable"] is True
    assert t_out["errors"][0]["category"] == "external_service_error"


def test_combined_parallel_branches_and_ref_mismatch_flag() -> None:
    dna = _FakeDnaEncoder()
    var = _FakeVariantAdapter()
    deps = WorkflowDependencies(
        dna_encoder=dna,
        blast_adapter=_FakeBlast("matched"),
        variant_adapter=var,
        retriever=_FakeRetriever([_sample_doc()]),
        llm=_FakeLlm(),
    )
    app = build_biomind_graph(deps)
    out = app.invoke(
        make_initial_state(
            "BIO-COMB-1",
            {
                "input_type": "combined",
                "sequence": {
                    "sequence": "ATGCCGTTAA",
                    "organism": "Homo sapiens",
                    "genome_assembly": "GRCh38",
                    "chromosome": "17",
                    "start_position": 100,
                    "strand": "+",
                },
                "variant": {
                    "representation": "genomic",
                    "organism": "Homo sapiens",
                    "genome_assembly": "GRCh38",
                    "chromosome": "17",
                    "position": 103,
                    "reference_allele": "G",  # Actual base at 103 is C -> mismatch!
                    "alternate_allele": "T",
                },
                "research_question": "Check both inputs together.",
            },
        )
    )
    assert dna.calls == 1
    assert var.calls == 1
    checks = {c["check_name"]: c for c in out["verification_results"]}
    assert checks["reference_allele_consistency"]["passed"] is False
    assert out["final_report"]["verification_passed"] is False


def test_invalid_input_routes_to_error_handler_without_running_models() -> None:
    dna = _FakeDnaEncoder()
    var = _FakeVariantAdapter()
    deps = WorkflowDependencies(dna_encoder=dna, variant_adapter=var, llm=_FakeLlm())
    app = build_biomind_graph(deps)
    out = app.invoke(
        make_initial_state(
            "BIO-BAD-1",
            {
                "input_type": "variant",
                "variant": {
                    "representation": "genomic",
                    "organism": "Homo sapiens",
                    # missing genome_assembly!
                    "chromosome": "17",
                    "position": 7674220,
                    "reference_allele": "C",
                    "alternate_allele": "T",
                },
                "research_question": "Should be rejected.",
            },
        )
    )
    assert dna.calls == 0
    assert var.calls == 0
    assert out["final_report"]["verification_passed"] is False
    assert out["final_report"]["is_partial"] is True
    assert out["errors"][0]["category"] == "validation_error"


def test_poor_retrieval_and_qwen_truncation_are_flagged() -> None:
    deps = WorkflowDependencies(
        dna_encoder=_FakeDnaEncoder(),
        blast_adapter=_FakeBlast("matched"),
        retriever=_FakeRetriever([_sample_doc(rerank_score=-1.5)]),
        llm=_FakeLlm("Cut off answer...", truncated=True),
        min_rerank_score=0.0,
    )
    app = build_biomind_graph(deps)
    out = app.invoke(
        make_initial_state(
            "BIO-QUAL-1",
            {
                "input_type": "sequence",
                "sequence": "ATGGAGGAGCCGCAGTCAGA",
                "research_question": "Check low relevance and truncation.",
            },
        )
    )
    report = out["final_report"]
    assert report["is_partial"] is True
    assert any("low relevance" in w.lower() for w in report["uncertainty_and_limitations"])
    assert any("token limit" in w.lower() for w in report["uncertainty_and_limitations"])


def test_no_redis_or_celery_in_biomind_package() -> None:
    for py_file in Path("biomind").rglob("*.py"):
        text = py_file.read_text(encoding="utf-8").lower()
        assert "import redis" not in text, f"Forbidden Redis import in {py_file}"
        assert "from redis" not in text, f"Forbidden Redis import in {py_file}"
        assert "import celery" not in text, f"Forbidden Celery import in {py_file}"
        assert "from celery" not in text, f"Forbidden Celery import in {py_file}"

    with pytest.raises(ValueError, match="database_url"):
        with create_postgres_checkpointer(""):
            pass
