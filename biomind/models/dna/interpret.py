"""Translators that turn raw DNABERT-2 & NT-v2-500M outputs into meaningful,
scientifically honest research insights (zero hallucinated biology).

Every number reported here comes directly from:
- Real pooled/window embeddings (L2 norm, dispersion, active dimensions, peak concentration,
  window-to-window cosine homogeneity).
- Real tokenizer behavior (BPE compression ratio vs fixed 6-mer coverage).
- Real Ref vs Alt embedding perturbation (when a combined variant maps to the sequence).
- Real NT-v2-500M masked-LM evolutionary log-odds ratio (log P(ALT) - log P(REF)).
- Optional validated fine-tuned promoter_all LoRA head (when installed & enabled).

Vector spaces remain strictly separated (768-dim DNABERT-2 vs 1024-dim NT-500M vs 384-dim text).
"""

from __future__ import annotations

import math
from typing import Any


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return float(dot / (na * nb))


def _l2(a: list[float], b: list[float]) -> float:
    return float(math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b))))


def compute_embedding_stats(vec: list[float]) -> dict[str, Any]:
    """Compute interpretable geometric telemetry for one pooled DNA embedding."""
    if not vec:
        return {}
    n = len(vec)
    mean = sum(vec) / n
    var = sum((x - mean) ** 2 for x in vec) / n
    std = math.sqrt(var)
    sq_sum = sum(x * x for x in vec)
    l2_norm = math.sqrt(sq_sum)
    min_val = min(vec)
    max_val = max(vec)

    # Active dimensions carrying meaningful magnitude (> 10% of std, floor 1e-4)
    thresh = max(1e-4, std * 0.1)
    active = sum(1 for x in vec if abs(x - mean) >= thresh)
    active_pct = round(100.0 * active / n, 1)

    # Energy concentration in top-10 largest-magnitude dimensions
    top_k = min(10, n)
    top_sq = sum(sorted((x * x for x in vec), reverse=True)[:top_k])
    top_energy_pct = round(100.0 * top_sq / sq_sum, 1) if sq_sum > 0 else 0.0

    # Baseline uniform energy for top-10 out of n dims is 10/n (~1.3% for 768, ~1.0% for 1024)
    baseline_pct = round(100.0 * top_k / n, 2)
    concentration_ratio = round(top_energy_pct / baseline_pct, 1) if baseline_pct > 0 else 0.0

    if top_energy_pct >= 25.0:
        signal_shape = "Sharply peaked"
        shape_note = (
            "A small set of latent features dominates the representation, suggesting strong "
            "localized motif or compositional cues."
        )
    elif top_energy_pct >= 8.0:
        signal_shape = "Moderately concentrated"
        shape_note = (
            "Signal is moderately focused across key latent dimensions alongside distributed context."
        )
    else:
        signal_shape = "Broadly distributed"
        shape_note = (
            "Signal is spread evenly across many latent dimensions, typical of balanced "
            "genomic context without one dominant outlier feature."
        )

    return {
        "dim": n,
        "l2_norm": round(l2_norm, 3),
        "mean": round(mean, 5),
        "std": round(std, 4),
        "min_val": round(min_val, 4),
        "max_val": round(max_val, 4),
        "active_dims": active,
        "active_dims_pct": active_pct,
        "top_10_energy_pct": top_energy_pct,
        "concentration_ratio": concentration_ratio,
        "signal_shape": signal_shape,
        "shape_note": shape_note,
    }


def _classify_perturbation(cos_dist: float, rel_l2_pct: float) -> tuple[str, str]:
    if cos_dist >= 0.05 or rel_l2_pct >= 30.0:
        return (
            "Strong representation shift",
            "Substituting this allele markedly alters how the model encodes the surrounding sequence context. "
            "This prioritizes the locus for functional follow-up (not proof of pathogenicity).",
        )
    if cos_dist >= 0.01 or rel_l2_pct >= 12.0:
        return (
            "Moderate representation shift",
            "The model detects a noticeable contextual difference between REF and ALT alleles, "
            "consistent with a potentially motif-adjacent or structurally sensitive change.",
        )
    if cos_dist >= 0.001 or rel_l2_pct >= 3.5:
        return (
            "Mild representation shift",
            "The alternate allele causes a small shift in sequence embedding relative to the reference context.",
        )
    return (
        "Minimal representation shift",
        "The model encodes REF and ALT sequences almost identically in its representation space "
        "(note: subtle functional effects can still occur outside the model's sensitivity).",
    )


def build_variant_perturbation_dict(
    *,
    ref_vec: list[float],
    alt_vec: list[float],
    ref_base: str,
    alt_base: str,
    position_in_seq: int | None = None,
    genomic_label: str | None = None,
) -> dict[str, Any]:
    """Compute transparent same-space REF vs ALT embedding shift metrics."""
    cos_sim = _cosine(ref_vec, alt_vec)
    cos_dist = max(0.0, 1.0 - cos_sim)
    l2_dist = _l2(ref_vec, alt_vec)
    ref_norm = math.sqrt(sum(x * x for x in ref_vec))
    rel_l2_pct = (100.0 * l2_dist / ref_norm) if ref_norm > 0 else 0.0
    tier, interp = _classify_perturbation(cos_dist, rel_l2_pct)
    return {
        "genomic_label": genomic_label,
        "ref_base": ref_base,
        "alt_base": alt_base,
        "position_in_seq": position_in_seq,
        "cosine_similarity": round(cos_sim, 6),
        "cosine_distance": round(cos_dist, 6),
        "l2_distance": round(l2_dist, 4),
        "relative_l2_pct": round(rel_l2_pct, 2),
        "shift_tier": tier,
        "interpretation": interp,
        "note": "In-silico embedding perturbation signal only — never a clinical pathogenicity score.",
    }


def classify_mlm_llr(llr: float) -> tuple[str, str]:
    """Translate NT-500M masked-LM log-odds ratio (log P(ALT) - log P(REF))."""
    if llr <= -2.0:
        return (
            "Strongly disfavored (constrained)",
            "The alternate allele is much less expected than the reference allele in this multi-species "
            "genomic context, suggesting potential evolutionary constraint.",
        )
    if llr <= -0.75:
        return (
            "Moderately disfavored",
            "The model assigns noticeably lower likelihood to the alternate allele than the reference allele.",
        )
    if llr < 0.75:
        return (
            "Contextually neutral / tolerated",
            "REF and ALT alleles receive comparable likelihoods from the masked language model context.",
        )
    return (
        "Favored relative to reference",
        "The alternate allele fits the surrounding multi-species sequence context slightly better than the reference.",
    )


def summarize_dnabert2_output(
    emb_result: Any,
    *,
    variant_perturbation: dict[str, Any] | None = None,
    promoter_prediction: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Translate a DnaEmbeddingResult into structured, human-readable report insights."""
    windows = list(getattr(emb_result, "windows", []) or [])
    win_embs = list(getattr(emb_result, "window_embeddings", []) or [])
    pooled = list(getattr(emb_result, "pooled_embedding", []) or [])
    seq_len = int(getattr(emb_result, "sequence_length", 0))

    total_tokens = sum(int(getattr(w, "token_count", 0)) for w in windows)
    bp_per_token = round(seq_len / total_tokens, 2) if total_tokens > 0 else None

    if bp_per_token is None:
        tok_label = "Unavailable"
        tok_explanation = "Tokenization ratio could not be computed."
    elif bp_per_token >= 5.2:
        tok_label = "High compression (common / repetitive motifs)"
        tok_explanation = (
            f"BPE compressed {seq_len:,} bp into {total_tokens} tokens ({bp_per_token} bp/token). "
            "Frequent, repetitive, or low-complexity genomic motifs tend to merge into longer tokens."
        )
    elif bp_per_token >= 3.8:
        tok_label = "Typical genomic grammar"
        tok_explanation = (
            f"BPE tokenized {seq_len:,} bp into {total_tokens} tokens ({bp_per_token} bp/token), "
            "matching the normal distribution of multi-species DNA fragments seen during pretraining."
        )
    else:
        tok_label = "Low compression (unusual / high-entropy k-mers)"
        tok_explanation = (
            f"BPE used {total_tokens} tokens for {seq_len:,} bp ({bp_per_token} bp/token). "
            "Lower compression indicates rare, diverse, or atypical nucleotide patterns relative to common k-mers."
        )

    stats = compute_embedding_stats(pooled)

    # Per-window homogeneity & GC profile
    window_profile: list[dict[str, Any]] = []
    cos_values: list[float] = []
    for idx, win in enumerate(windows):
        w_seq = str(getattr(win, "sequence", ""))
        w_len = len(w_seq)
        w_tok = int(getattr(win, "token_count", 0))
        gc = (w_seq.count("G") + w_seq.count("C"))
        known = max(1, w_len - w_seq.count("N"))
        gc_pct = round(100.0 * gc / known, 1) if w_len > 0 else 0.0
        vec = win_embs[idx] if idx < len(win_embs) else []
        w_norm = round(math.sqrt(sum(x * x for x in vec)), 3) if vec else None
        cos_to_mean = round(_cosine(vec, pooled), 4) if (vec and pooled) else None
        if cos_to_mean is not None:
            cos_values.append(cos_to_mean)
        window_profile.append(
            {
                "window_index": int(getattr(win, "window_index", idx)),
                "start_pos": int(getattr(win, "start_pos", 1)),
                "end_pos": int(getattr(win, "end_pos", seq_len)),
                "length_bp": w_len,
                "token_count": w_tok,
                "bp_per_token": round(w_len / w_tok, 2) if w_tok > 0 else None,
                "gc_pct": gc_pct,
                "l2_norm": w_norm,
                "cosine_to_mean": cos_to_mean,
            }
        )

    mean_cos = round(sum(cos_values) / len(cos_values), 4) if cos_values else None
    min_cos = min(cos_values) if cos_values else None
    for wp in window_profile:
        c = wp.get("cosine_to_mean")
        wp["is_outlier"] = bool(len(window_profile) > 1 and c is not None and c < 0.88)

    if len(window_profile) <= 1:
        consistency_label = "Single window (full sequence context)"
    elif min_cos is not None and min_cos >= 0.92:
        consistency_label = "Uniform across windows"
    elif min_cos is not None and min_cos >= 0.82:
        consistency_label = "Moderate regional shift"
    else:
        consistency_label = "Strong regional transition"

    findings: list[str] = []
    if promoter_prediction:
        prob_pct = promoter_prediction["promoter_probability"] * 100.0
        findings.append(
            f"Fine-tuned promoter classifier (`promoter_all` LoRA, test AUROC {promoter_prediction['model_auroc']:.4f}): "
            f"{prob_pct:.1f}% promoter-like probability ({promoter_prediction['confidence_tier']})."
        )
    if variant_perturbation:
        findings.append(
            f"REF→ALT embedding shift ({variant_perturbation['ref_base']}>{variant_perturbation['alt_base']}): "
            f"{variant_perturbation['shift_tier']} "
            f"(cosine distance {variant_perturbation['cosine_distance']:.5f}, "
            f"relative L2 change {variant_perturbation['relative_l2_pct']:.1f}%)."
        )
    findings.append(tok_explanation)
    if stats:
        findings.append(
            f"Latent signal shape: {stats['signal_shape']} "
            f"({stats['active_dims']}/{stats['dim']} active dims, top-10 energy {stats['top_10_energy_pct']}%, "
            f"L2 norm {stats['l2_norm']}). {stats['shape_note']}"
        )
    if len(window_profile) > 1 and mean_cos is not None:
        outlier_count = sum(1 for wp in window_profile if wp.get("is_outlier"))
        findings.append(
            f"Multi-window homogeneity: {consistency_label} "
            f"(mean cosine to consensus {mean_cos:.3f}"
            + (f"; {outlier_count} divergent window(s) flagged)." if outlier_count else ").")
        )

    # One-line headline for card header
    if promoter_prediction:
        prob_pct = promoter_prediction["promoter_probability"] * 100.0
        headline = f"{promoter_prediction['label'].replace('_', ' ').title()} signal ({prob_pct:.1f}%) · {tok_label}"
    elif variant_perturbation:
        headline = f"{variant_perturbation['shift_tier']} on ALT allele · {tok_label}"
    else:
        headline = f"{tok_label} · {stats.get('signal_shape', 'Encoded')}"

    return {
        "model_id": emb_result.model_id,
        "model_revision": emb_result.model_revision,
        "device": getattr(emb_result, "device", None),
        "embedding_dim": emb_result.embedding_dim,
        "sequence_length": seq_len,
        "window_count": len(windows),
        "total_tokens": total_tokens,
        "bp_per_token": bp_per_token,
        "tokenization_label": tok_label,
        "tokenization_explanation": tok_explanation,
        "embedding_stats": stats,
        "window_profile": window_profile,
        "window_consistency_mean": mean_cos,
        "window_consistency_label": consistency_label,
        "promoter_prediction": promoter_prediction,
        "variant_perturbation": variant_perturbation,
        "headline": headline,
        "plain_language_findings": findings,
        "note": emb_result.note,
    }


def summarize_nt500m_output(
    nt_result: Any,
    *,
    max_tokens_capacity: int = 1000,
    variant_perturbation: dict[str, Any] | None = None,
    masked_lm_signal: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Translate an NtEmbeddingResult into structured, human-readable report insights."""
    pooled = list(getattr(nt_result, "pooled_embedding", []) or [])
    seq_len = int(getattr(nt_result, "sequence_length", 0))
    tok_count = int(getattr(nt_result, "token_count", 0))
    truncated = bool(getattr(nt_result, "truncated", False))

    # Account for [CLS] token (NT-v2 uses 6-mer non-overlapping tokens + 1 CLS token)
    content_tokens = max(1, tok_count - 1)
    est_covered_bp = min(seq_len, content_tokens * 6)
    coverage_pct = round(100.0 * est_covered_bp / seq_len, 1) if seq_len > 0 else 100.0
    bp_per_token = round(est_covered_bp / content_tokens, 2) if content_tokens > 0 else None

    if truncated:
        tok_explanation = (
            f"6-mer tokenizer reached the {max_tokens_capacity}-token window limit, covering roughly "
            f"the first {coverage_pct:.1f}% (~{est_covered_bp:,} bp) of the {seq_len:,} bp sequence."
        )
    else:
        tok_explanation = (
            f"Fixed 6-mer tokenization covered 100% of the {seq_len:,} bp sequence using "
            f"{tok_count} tokens ({tok_count}/{max_tokens_capacity} window capacity)."
        )

    stats = compute_embedding_stats(pooled)

    findings: list[str] = []
    if masked_lm_signal:
        findings.append(
            f"Masked-LM evolutionary signal (ΔLLR = {masked_lm_signal['llr_alt_minus_ref']:+.3f}): "
            f"{masked_lm_signal['constraint_tier']} — {masked_lm_signal['interpretation']}"
        )
    if variant_perturbation:
        findings.append(
            f"REF→ALT embedding shift ({variant_perturbation['ref_base']}>{variant_perturbation['alt_base']}): "
            f"{variant_perturbation['shift_tier']} "
            f"(cosine distance {variant_perturbation['cosine_distance']:.5f}, "
            f"relative L2 change {variant_perturbation['relative_l2_pct']:.1f}%)."
        )
    findings.append(tok_explanation)
    if stats:
        findings.append(
            f"Multi-species latent signal: {stats['signal_shape']} "
            f"({stats['active_dims']}/{stats['dim']} active dims, top-10 energy {stats['top_10_energy_pct']}%, "
            f"L2 norm {stats['l2_norm']}). {stats['shape_note']}"
        )

    if masked_lm_signal:
        headline = f"{masked_lm_signal['constraint_tier']} (ΔLLR {masked_lm_signal['llr_alt_minus_ref']:+.2f})"
    elif variant_perturbation:
        headline = f"{variant_perturbation['shift_tier']} · {coverage_pct:.0f}% 6-mer coverage"
    else:
        headline = f"{stats.get('signal_shape', 'Encoded')} · {coverage_pct:.0f}% 6-mer coverage"

    return {
        "model_id": nt_result.model_id,
        "model_revision": nt_result.model_revision,
        "device": getattr(nt_result, "device", None),
        "embedding_dim": nt_result.embedding_dim,
        "sequence_length": seq_len,
        "token_count": tok_count,
        "max_tokens_capacity": max_tokens_capacity,
        "context_coverage_pct": coverage_pct,
        "bp_per_token": bp_per_token,
        "truncated": truncated,
        "tokenization_scheme": "Fixed 6-mer multi-species vocabulary",
        "tokenization_explanation": tok_explanation,
        "embedding_stats": stats,
        "variant_perturbation": variant_perturbation,
        "masked_lm_signal": masked_lm_signal,
        "headline": headline,
        "plain_language_findings": findings,
        "note": nt_result.note,
    }


def build_model_consensus(
    dnabert_summary: dict[str, Any] | None,
    nt_summary: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Summarize side-by-side agreement WITHOUT comparing incompatible vector spaces."""
    if not dnabert_summary and not nt_summary:
        return None

    rows: list[dict[str, Any]] = []
    if dnabert_summary:
        rows.append(
            {
                "model_name": "DNABERT-2 (117M)",
                "embedding_dim": dnabert_summary.get("embedding_dim"),
                "tokenization": f"BPE ({dnabert_summary.get('bp_per_token') or '—'} bp/tok)",
                "coverage": f"{dnabert_summary.get('window_count', 1)} window(s)",
                "l2_norm": (dnabert_summary.get("embedding_stats") or {}).get("l2_norm"),
                "signal_shape": (dnabert_summary.get("embedding_stats") or {}).get("signal_shape"),
                "variant_shift": (dnabert_summary.get("variant_perturbation") or {}).get("shift_tier"),
                "extra_signal": (
                    f"Promoter {dnabert_summary['promoter_prediction']['promoter_probability'] * 100:.1f}%"
                    if dnabert_summary.get("promoter_prediction")
                    else "Base encoder"
                ),
            }
        )
    if nt_summary:
        rows.append(
            {
                "model_name": "Nucleotide Transformer v2 (500M)",
                "embedding_dim": nt_summary.get("embedding_dim"),
                "tokenization": "Fixed 6-mer",
                "coverage": f"{nt_summary.get('context_coverage_pct', 100):.0f}% ({nt_summary.get('token_count', 0)} tok)",
                "l2_norm": (nt_summary.get("embedding_stats") or {}).get("l2_norm"),
                "signal_shape": (nt_summary.get("embedding_stats") or {}).get("signal_shape"),
                "variant_shift": (nt_summary.get("variant_perturbation") or {}).get("shift_tier"),
                "extra_signal": (
                    f"MLM ΔLLR {nt_summary['masked_lm_signal']['llr_alt_minus_ref']:+.2f}"
                    if nt_summary.get("masked_lm_signal")
                    else "Base encoder"
                ),
            }
        )

    agreement_status = "Single model active"
    agreement_note = (
        "Run with both DNABERT-2 and Nucleotide Transformer enabled to compare cross-architecture stability."
    )
    if dnabert_summary and nt_summary:
        dp = dnabert_summary.get("variant_perturbation")
        np_ = nt_summary.get("variant_perturbation")
        if dp and np_:
            if dp["shift_tier"] == np_["shift_tier"]:
                agreement_status = f"Aligned ({dp['shift_tier']})"
                agreement_note = (
                    "Both DNA foundation models independently place the REF→ALT embedding shift "
                    "in the same sensitivity tier within their own separate vector spaces."
                )
            else:
                agreement_status = "Divergent sensitivity"
                agreement_note = (
                    f"DNABERT-2 reports '{dp['shift_tier']}' while NT-v2-500M reports "
                    f"'{np_['shift_tier']}'. Differences reflect BPE vs 6-mer tokenization and "
                    "pretraining corpora — treat as complementary signals."
                )
        else:
            d_shape = (dnabert_summary.get("embedding_stats") or {}).get("signal_shape")
            n_shape = (nt_summary.get("embedding_stats") or {}).get("signal_shape")
            if d_shape and n_shape and d_shape == n_shape:
                agreement_status = f"Consistent signal shape ({d_shape})"
                agreement_note = (
                    "Both architectures exhibit comparable latent energy distribution for this sequence. "
                    "Supply a combined sequence + mapped variant to measure REF→ALT shift agreement."
                )
            else:
                agreement_status = "Complementary profiles"
                agreement_note = (
                    f"DNABERT-2 is '{d_shape or 'n/a'}' while NT-v2-500M is '{n_shape or 'n/a'}'. "
                    "This reflects distinct architectures (BPE 117M vs 6-mer 500M)."
                )

    return {
        "models_compared": len(rows),
        "agreement_status": agreement_status,
        "agreement_note": agreement_note,
        "comparison_rows": rows,
        "space_separation_note": (
            "DNABERT-2 (768-dim), Nucleotide Transformer v2 (1024-dim), and BGE text (384-dim) "
            "spaces are strictly separated — BioMind never computes cross-space cosine similarity."
        ),
    }
