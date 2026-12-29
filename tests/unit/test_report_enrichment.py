"""Unit tests for deterministic DNA sequence features, DNABERT-2/NT-500M signal translators,
and enriched StructuredReport fields."""

from __future__ import annotations

from biomind.agents import build_biomind_graph, make_initial_state
from biomind.agents.nodes import WorkflowDependencies
from biomind.bioinformatics.sequence import analyze_dna_sequence
from biomind.models.dna import (
    DnaEmbeddingResult,
    DnaWindow,
    NtEmbeddingResult,
    VariantSequenceComparison,
    build_model_consensus,
    build_variant_perturbation_dict,
    classify_mlm_llr,
    compute_embedding_stats,
    summarize_dnabert2_output,
    summarize_nt500m_output,
)


def test_analyze_dna_sequence_composition_motifs_and_orf() -> None:
    # Includes canonical 7-bp TATA box (TATAAAA), Sp1 GC box, Poly-A signal, and a complete ATG->TAA ORF (42 bp / 13 aa)
    seq = (
        "TATAAAAGGCCGGGCGGCCGGCC"
        "ATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAGCCCCCTTAA"
        "GCGCGCGCGCGCGCGCGCGCGAATAAA"
    )
    prof = analyze_dna_sequence(seq)
    assert prof["length_bp"] == len(seq)
    assert sum(prof["base_counts"].values()) == len(seq)
    assert 0.0 <= prof["gc_content_pct"] <= 100.0
    assert 0.0 <= prof["shannon_entropy_bits"] <= 2.0
    assert prof["estimated_tm_c"] is not None
    assert len(prof["gc_profile"]) >= 2

    motif_names = {m["motif"] for m in prof["regulatory_motifs"]["summary"]}
    assert "TATA box" in motif_names
    assert "GC box (Sp1)" in motif_names
    assert "Poly-A signal" in motif_names

    assert len(prof["orfs"]) >= 1
    top_orf = prof["orfs"][0]
    assert top_orf["length_bp"] == 42
    assert top_orf["length_aa"] == 13
    assert top_orf["protein_preview"].startswith("MEEPQSDPSVEPP")
    assert "bp sequence" in prof["plain_language_summary"]


def test_embedding_stats_distinguishes_uniform_vs_peaked() -> None:
    uniform = [0.5] * 768
    u_stats = compute_embedding_stats(uniform)
    assert u_stats["dim"] == 768
    assert u_stats["signal_shape"] == "Broadly distributed"

    peaked = [10.0, 8.0] + [0.05] * 766
    p_stats = compute_embedding_stats(peaked)
    assert p_stats["signal_shape"] == "Sharply peaked"
    assert p_stats["top_10_energy_pct"] > 90.0


def test_dnabert2_and_nt500m_translators_and_consensus() -> None:
    ref_vec = [0.1] * 768
    alt_vec = [0.1] * 768
    alt_vec[0] = 0.9
    alt_vec[1] = -0.5

    emb = DnaEmbeddingResult(
        model_id="zhihan1996/DNABERT-2-117M",
        model_revision="rev1",
        device="cpu",
        dtype_name="float32",
        sequence_length=600,
        sequence_checksum="abc",
        embedding_dim=768,
        pooled_embedding=ref_vec,
        window_embeddings=[ref_vec, alt_vec],
        windows=[
            DnaWindow(0, 1, 350, "ACGT" * 87 + "AC", 70, "+"),
            DnaWindow(1, 301, 600, "GCGC" * 75, 50, "+"),
        ],
    )
    d_pert = build_variant_perturbation_dict(
        ref_vec=ref_vec,
        alt_vec=alt_vec,
        ref_base="C",
        alt_base="T",
        position_in_seq=12,
        genomic_label="chr17:111:C>T",
    )
    d_sum = summarize_dnabert2_output(emb, variant_perturbation=d_pert)
    assert d_sum["bp_per_token"] == 5.0
    assert d_sum["window_count"] == 2
    assert len(d_sum["window_profile"]) == 2
    assert d_sum["variant_perturbation"]["shift_tier"] == "Strong representation shift"
    assert d_sum["plain_language_findings"]

    nt_res = NtEmbeddingResult(
        model_id="InstaDeepAI/nucleotide-transformer-v2-500m-multi-species",
        model_revision="rev2",
        device="cuda",
        dtype_name="float32",
        sequence_length=600,
        sequence_checksum="def",
        embedding_dim=1024,
        token_count=101,
        truncated=False,
        pooled_embedding=[0.2] * 1024,
    )
    tier, _ = classify_mlm_llr(-2.6)
    assert "constrained" in tier.lower()
    nt_sum = summarize_nt500m_output(
        nt_res,
        masked_lm_signal={
            "ref_base": "C",
            "alt_base": "T",
            "llr_alt_minus_ref": -2.6,
            "ref_log_prob": -0.4,
            "alt_log_prob": -3.0,
            "constraint_tier": tier,
            "interpretation": "Constrained context.",
        },
    )
    assert nt_sum["context_coverage_pct"] == 100.0
    assert "constrained" in nt_sum["headline"].lower()

    consensus = build_model_consensus(d_sum, nt_sum)
    assert consensus is not None
    assert consensus["models_compared"] == 2
    assert "strictly separated" in consensus["space_separation_note"].lower()


def test_combined_workflow_populates_enriched_report_and_ref_alt_shift() -> None:
    class _FakeDna:
        def _mk(self, seq: str, val: float) -> DnaEmbeddingResult:
            vec = [val] * 768
            return DnaEmbeddingResult(
                model_id="zhihan1996/DNABERT-2-117M",
                model_revision="rev1",
                device="cpu",
                dtype_name="float32",
                sequence_length=len(seq),
                sequence_checksum="chk",
                embedding_dim=768,
                pooled_embedding=vec,
                window_embeddings=[vec],
                windows=[DnaWindow(0, 1, len(seq), seq, 10, "+")],
            )

        def encode_sequence(self, seq: str, *, strand: str = "+") -> DnaEmbeddingResult:
            return self._mk(seq, 0.2)

        def compare_ref_and_alt(self, ref_seq: str, alt_seq: str, *, strand: str = "+") -> VariantSequenceComparison:
            ref = self._mk(ref_seq, 0.2)
            alt_vec = [0.2] * 768
            alt_vec[0] = 0.8
            alt = DnaEmbeddingResult(
                model_id=ref.model_id,
                model_revision=ref.model_revision,
                device=ref.device,
                dtype_name=ref.dtype_name,
                sequence_length=len(alt_seq),
                sequence_checksum="chk2",
                embedding_dim=768,
                pooled_embedding=alt_vec,
                window_embeddings=[alt_vec],
                windows=ref.windows,
            )
            return VariantSequenceComparison(ref, alt, 0.99, 0.6)

    class _FakeNt:
        def encode_sequence(self, seq: str) -> NtEmbeddingResult:
            return NtEmbeddingResult(
                model_id="InstaDeepAI/nucleotide-transformer-v2-500m-multi-species",
                model_revision="rev2",
                device="cuda",
                dtype_name="float32",
                sequence_length=len(seq),
                sequence_checksum="ntchk",
                embedding_dim=1024,
                token_count=6,
                truncated=False,
                pooled_embedding=[0.3] * 1024,
            )

        def score_ref_and_alt(self, ref_seq: str, alt_seq: str, **kwargs):
            return {
                "variant_perturbation": build_variant_perturbation_dict(
                    ref_vec=[0.3] * 1024,
                    alt_vec=[0.3] * 1023 + [0.9],
                    ref_base=kwargs["ref_base"],
                    alt_base=kwargs["alt_base"],
                    position_in_seq=kwargs["position_in_seq"],
                    genomic_label=kwargs["genomic_label"],
                ),
                "masked_lm_signal": {
                    "ref_base": kwargs["ref_base"],
                    "alt_base": kwargs["alt_base"],
                    "position_in_seq": kwargs["position_in_seq"],
                    "ref_log_prob": -0.5,
                    "alt_log_prob": -2.1,
                    "llr_alt_minus_ref": -1.6,
                    "constraint_tier": "Moderately disfavored",
                    "interpretation": "Lower likelihood in context.",
                },
            }

    app = build_biomind_graph(WorkflowDependencies(dna_encoder=_FakeDna(), nt_encoder=_FakeNt()))
    out = app.invoke(
        make_initial_state(
            "BIO-ENRICH-1",
            {
                "input_type": "combined",
                "sequence": {
                    "sequence": "ATGCCGTTAAAGGCGGCG",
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
                    "reference_allele": "C",
                    "alternate_allele": "T",
                },
                "research_question": "Translate DNABERT-2 and NT-500M signals for this locus.",
            },
        )
    )
    report = out["final_report"]
    assert report["sequence_profile"]["length_bp"] == 18
    assert report["model_insights"]["dnabert2"]["variant_perturbation"]["ref_base"] == "C"
    assert report["model_insights"]["nucleotide_transformer"]["masked_lm_signal"]["llr_alt_minus_ref"] == -1.6
    assert report["model_insights"]["consensus"]["models_compared"] == 2
    assert report["executive_metrics"]["active_model_count"] == 2
    assert len(report["verification_checks"]) >= 1
    assert len(report["next_steps"]) >= 1
    assert "DNA Model Signals" in report["interpretation"]
