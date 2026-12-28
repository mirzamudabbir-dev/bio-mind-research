"""Offline tests for the L4 upgrade: Nucleotide Transformer 500M, Qwen3-4B config, and AlphaGenome."""

from __future__ import annotations

from pathlib import Path

from biomind.agents import build_biomind_graph
from biomind.agents.nodes import WorkflowDependencies
from biomind.bioinformatics.variants import AlphaGenomeAdapter
from biomind.models.config import (
    DNA_EMBEDDING_DIM,
    NT_EMBEDDING_DIM,
    NT_MODEL_REVISION,
    QWEN4B_MODEL_REVISION,
    TEXT_EMBEDDING_DIM,
)
from biomind.models.dna import NtEmbeddingResult, NucleotideTransformerEncoder

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_embedding_dimensions_are_all_distinct() -> None:
    assert len({TEXT_EMBEDDING_DIM, DNA_EMBEDDING_DIM, NT_EMBEDDING_DIM}) == 3


def test_alphagenome_adapter_guards_assembly_and_missing_key() -> None:
    unconfigured = AlphaGenomeAdapter(api_key="")
    res_unconf = unconfigured.score_grch38_variant(
        chromosome="17",
        position=7674220,
        reference_allele="C",
        alternate_allele="T",
        genome_assembly="GRCh38",
    )
    assert res_unconf.status == "unconfigured"
    assert "non-commercial" in res_unconf.note.lower()

    res_grch37 = AlphaGenomeAdapter(api_key="test-key").score_grch38_variant(
        chromosome="17",
        position=7577538,
        reference_allele="C",
        alternate_allele="T",
        genome_assembly="GRCh37",
    )
    assert res_grch37.status == "unsupported_assembly"

    res_ok = AlphaGenomeAdapter(
        api_key="test-key",
        client_factory=lambda **kw: [{"variant_scorer": "RNA_SEQ", "raw_score": 0.42}],
    ).score_grch38_variant(
        chromosome="chr17",
        position=7674220,
        reference_allele="c",
        alternate_allele="t",
        genome_assembly="GRCh38",
    )
    assert res_ok.status == "annotated"
    assert res_ok.scores[0]["raw_score"] == 0.42
    assert "not a clinical diagnosis" in res_ok.note.lower()


def test_workflow_includes_nt_500m_and_alphagenome_in_computed_results() -> None:
    class _FakeNt:
        def encode_sequence(self, seq: str):
            return NtEmbeddingResult(
                model_id="InstaDeepAI/nucleotide-transformer-v2-500m-multi-species",
                model_revision=NT_MODEL_REVISION,
                device="cuda",
                dtype_name="float16",
                sequence_length=len(seq),
                sequence_checksum="abc",
                embedding_dim=NT_EMBEDDING_DIM,
                token_count=12,
                truncated=False,
                pooled_embedding=[0.0] * NT_EMBEDDING_DIM,
            )

    ag = AlphaGenomeAdapter(
        api_key="test-key",
        client_factory=lambda **kw: [{"variant_scorer": "RNA_SEQ", "raw_score": 0.15}],
    )
    graph = build_biomind_graph(
        WorkflowDependencies(nt_encoder=_FakeNt(), alphagenome_adapter=ag)
    )
    out = graph.invoke(
        {
            "research_id": "BIO-L4-1",
            "raw_request": {
                "input_type": "combined",
                "sequence": {"sequence": "ATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAG", "sequence_format": "raw"},
                "variant": {
                    "representation": "genomic",
                    "organism": "Homo sapiens",
                    "genome_assembly": "GRCh38",
                    "chromosome": "17",
                    "position": 7674220,
                    "reference_allele": "C",
                    "alternate_allele": "T",
                },
                "research_question": "Run NT-500M and AlphaGenome together.",
            },
        }
    )
    computed = out["computed_results"]
    assert any("Nucleotide Transformer" in c for c in computed)
    assert any("AlphaGenome v2" in c and "non-commercial" in c.lower() for c in computed)


def test_modal_app_uses_l4_and_pins_upgraded_models() -> None:
    text = (REPO_ROOT / "deploy" / "modal_app.py").read_text(encoding="utf-8")
    assert 'gpu="L4"' in text or 'gpu=["L4", "A10G"]' in text
    assert NT_MODEL_REVISION in text
    assert QWEN4B_MODEL_REVISION in text
    assert NucleotideTransformerEncoder().expected_dim == NT_EMBEDDING_DIM
