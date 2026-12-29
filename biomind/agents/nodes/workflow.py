"""Workflow nodes for BioMind's stateful LangGraph research pipeline.

Design rules:
- Keep deterministic checks in code (never ask an LLM alone to verify claims).
- Never invent gene identities, disease associations, or missing citations.
- Separate database facts, computed signals, literature evidence, interpretation,
  and uncertainty/limitations in every report.
- Treat external API failures as retryable errors separate from bad user input.
"""

from __future__ import annotations

import math
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Callable

from pydantic import ValidationError

from biomind.agents.state import BioMindState, StructuredReport, VerificationCheck
from biomind.bioinformatics.alignment.compare import compare_dna_sequences
from biomind.bioinformatics.alignment.taxonomy import identify_species
from biomind.bioinformatics.blood_group import (
    detect_blood_group,
    detect_blood_group_for_comparison,
)
from biomind.bioinformatics.errors import ExternalServiceError
from biomind.bioinformatics.sequence.features import analyze_dna_sequence
from biomind.models.dna.interpret import (
    build_model_consensus,
    build_variant_perturbation_dict,
    summarize_dnabert2_output,
    summarize_nt500m_output,
)
from biomind.schemas import (
    CombinedRequest,
    CompareRequest,
    ResearchRequestAdapter,
    SequenceRequest,
    VariantRequest,
)

MAX_COMPARE_BLAST_UNIQUE = 5
MAX_COMPARE_EMBED_UNIQUE = 10


_CITATION_BRACKET_RE = re.compile(r"\[(\d+)\]")


def _budget_list(items: list[str], *, max_items: int = 12, max_chars: int = 2400) -> list[str]:
    """Keep prompt sections bounded so large compare dossiers never drop warnings/citations."""
    if not items:
        return ["None"]
    kept: list[str] = []
    used = 0
    for item in items[:max_items]:
        piece = item if len(item) <= 450 else item[:447] + "..."
        if used + len(piece) > max_chars and kept:
            break
        kept.append(piece)
        used += len(piece)
    remaining = len(items) - len(kept)
    if remaining > 0:
        kept.append(f"(... {remaining} additional item(s) omitted from synthesis prompt; see full report sections.)")
    return kept


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float | None:
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return None
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return None
    return round(dot / (norm_a * norm_b), 4)

_GENE_TOKEN_RE = re.compile(r"\b[A-Z][A-Z0-9]{2,9}\b")
_COMMON_NON_GENES = frozenset(
    {
        "DNA",
        "RNA",
        "SNP",
        "NGS",
        "VEP",
        "BLAST",
        "BLASTN",
        "FASTA",
        "VCF",
        "HGVS",
        "PDF",
        "XML",
        "GRCH37",
        "GRCH38",
        "NCBI",
        "DOI",
        "PMID",
        "PMCID",
        "RRF",
        "BGE",
        "LLM",
        "URL",
        "JSON",
        "MODERATE",
        "HIGH",
        "LOW",
        "MODIFIER",
    }
)


@dataclass
class WorkflowDependencies:
    """Injectable models, adapters, and retriever used by workflow nodes."""

    dna_encoder: Any = None
    dnabert_s_encoder: Any = None
    species_panel: Any = None
    nt_encoder: Any = None
    blast_adapter: Any = None
    taxonomy_adapter: Any = None
    protein_adapter: Any = None
    variant_adapter: Any = None
    clinvar_adapter: Any = None
    gnomad_adapter: Any = None
    alphagenome_adapter: Any = None
    retriever: Any = None
    reranker: Any = None
    llm: Any = None
    top_k_evidence: int = 5
    max_report_tokens: int = 512
    min_rerank_score: float = 0.0


def _error_record(stage: str, error: Exception, *, retryable: bool, category: str) -> dict[str, Any]:
    return {
        "stage": stage,
        "category": category,
        "retryable": retryable,
        "type": type(error).__name__,
        "message": str(error),
    }


def _normalize_doc_item(doc: Any) -> dict[str, Any]:
    """Accept either a LangChain Document or a plain dict passage."""
    if isinstance(doc, dict):
        meta = dict(doc.get("metadata") or {})
        text = str(doc.get("page_content") or doc.get("text") or "")
        return {"text": text, "metadata": meta}
    meta = dict(getattr(doc, "metadata", {}) or {})
    text = str(getattr(doc, "page_content", "") or "")
    return {"text": text, "metadata": meta}


def _build_mapped_variant_alt_seq(
    cleaned_seq: str, seq_input: dict[str, Any], var_input: dict[str, Any] | None
) -> dict[str, Any] | None:
    """Construct an exact REF->ALT DNA sequence when a combined variant maps cleanly."""
    if not var_input or seq_input.get("mapping_status") != "matched":
        return None
    if var_input.get("representation") != "genomic":
        return None
    if (seq_input.get("strand") or "+") != "+":
        return None
    start_pos = seq_input.get("start_position")
    var_pos = var_input.get("position")
    ref = str(var_input.get("reference_allele") or "").upper()
    alt = str(var_input.get("alternate_allele") or "").upper()
    if start_pos is None or var_pos is None or not ref or not alt:
        return None
    idx = int(var_pos) - int(start_pos)
    if idx < 0 or idx + len(ref) > len(cleaned_seq):
        return None
    if cleaned_seq[idx : idx + len(ref)] != ref:
        return None
    alt_seq = cleaned_seq[:idx] + alt + cleaned_seq[idx + len(ref) :]
    chrom = var_input.get("chromosome")
    label = f"chr{chrom}:{var_pos}:{ref}>{alt}" if chrom else f"{var_pos}:{ref}>{alt}"
    return {
        "alt_sequence": alt_seq,
        "ref_base": ref,
        "alt_base": alt,
        "position_in_seq": idx + 1,
        "genomic_label": label,
    }


def _build_next_steps(
    *,
    input_type: str,
    seq_analysis: dict[str, Any] | None,
    variant_annotations: list[dict[str, Any]],
    citations: list[dict[str, Any]],
    verification_passed: bool,
    warnings: list[str],
) -> list[str]:
    """Deterministically propose practical next research checks based on report gaps."""
    steps: list[str] = []
    if seq_analysis:
        blast = seq_analysis.get("blast_result") or {}
        if blast.get("status") != "matched":
            steps.append(
                "Extend or verify sequence flanking bases and re-run NCBI BLASTn to establish a confident genomic locus before inferring gene function."
            )
        seq_prof = seq_analysis.get("sequence_profile") or {}
        if seq_prof.get("cpg_island_like") or seq_prof.get("cpg_enriched_short"):
            steps.append(
                "Cross-check CpG-rich promoter coordinates against ENCODE cCREs, ATAC-seq, or methylation tracks for tissue-specific regulatory activity."
            )
        dnabert = seq_analysis.get("embedding_summary") or {}
        if (dnabert.get("variant_perturbation") or {}).get("shift_tier") in {
            "Strong representation shift",
            "Moderate representation shift",
        }:
            steps.append(
                "Prioritize this locus for experimental or orthogonal functional follow-up (e.g., conservation phyloP/phastCons, SpliceAI, or reporter assay) to verify the model-detected sequence shift."
            )
        nt_sum = seq_analysis.get("nt_embedding_summary") or {}
        if (nt_sum.get("masked_lm_signal") or {}).get("constraint_tier") in {
            "Strongly disfavored (constrained)",
            "Moderately disfavored",
        }:
            steps.append(
                "Verify multi-species evolutionary constraint with UCSC phyloP/phastCons or GERP++ scores across the variant codon/motif."
            )
        if not dnabert.get("variant_perturbation") and input_type == "sequence":
            steps.append(
                "To probe variant sensitivity in DNABERT-2 and NT-v2-500M, re-run in Combined mode with a coordinate-anchored genomic variant mapped onto this sequence."
            )

    has_conflict = any(a.get("has_conflicting_clinical_records") for a in variant_annotations)
    if has_conflict:
        steps.append(
            "Review individual ClinVar submission dates, criteria, and expert-panel status directly — do not rely on a single conflicting label."
        )
    has_clinvar = any(a.get("source_name") == "ClinVar" and a.get("status") == "annotated" for a in variant_annotations)
    has_gnomad = any(a.get("source_name") == "gnomAD" and a.get("status") == "annotated" for a in variant_annotations)
    if input_type in {"variant", "combined"} and (not has_clinvar or not has_gnomad):
        steps.append(
            "Cross-check missing clinical or population database entries directly (ClinVar, gnomAD v4, dbSNP) using the explicit genome assembly."
        )
    if not citations:
        steps.append(
            "Import open-access papers for this gene or locus via Knowledge Base → Europe PMC search to ground the synthesis in peer-reviewed evidence."
        )
    if not verification_passed:
        steps.append(
            "Resolve the flagged verification check(s) below before sharing or exporting this dossier for downstream research."
        )
    if not steps:
        steps.append(
            "Archive this dossier or export Markdown/CSV/BibTeX for your lab notebook, and cross-validate key findings against primary database links above."
        )
    return steps[:6]


def make_nodes(deps: WorkflowDependencies) -> dict[str, Callable[[BioMindState], dict[str, Any]]]:
    """Create all LangGraph node functions bound to the supplied dependencies."""

    def input_validation(state: BioMindState) -> dict[str, Any]:
        raw = state.get("raw_request") or {}
        try:
            parsed = ResearchRequestAdapter.validate_python(raw)
        except ValidationError as error:
            return {
                "errors": [
                    _error_record(
                        "input_validation",
                        error,
                        retryable=False,
                        category="validation_error",
                    )
                ]
            }

        if isinstance(parsed, SequenceRequest):
            return {
                "input_type": "sequence",
                "research_question": parsed.research_question,
                "organism": parsed.organism,
                "genome_assembly": parsed.genome_assembly,
                "sequence_input": parsed.model_dump(),
                "variant_input": None,
            }

        if isinstance(parsed, VariantRequest):
            return {
                "input_type": "variant",
                "research_question": parsed.research_question,
                "organism": getattr(parsed.variant, "organism", None),
                "genome_assembly": getattr(parsed.variant, "genome_assembly", None),
                "sequence_input": None,
                "variant_input": parsed.variant.model_dump(),
            }

        if isinstance(parsed, CompareRequest):
            organisms = sorted(
                {s.organism for s in parsed.sequences if s.organism}
            )
            assemblies = sorted(
                {s.genome_assembly for s in parsed.sequences if s.genome_assembly}
            )
            return {
                "input_type": "compare",
                "research_question": parsed.research_question,
                "organism": ", ".join(organisms) if organisms else None,
                "genome_assembly": assemblies[0] if len(assemblies) == 1 else None,
                "sequence_input": None,
                "variant_input": None,
                "comparison_input": [s.model_dump() for s in parsed.sequences],
            }

        assert isinstance(parsed, CombinedRequest)
        warnings: list[str] = []
        if parsed.mapping_status != "matched":
            warnings.append(parsed.mapping_message)
        return {
            "input_type": "combined",
            "research_question": parsed.research_question,
            "organism": parsed.sequence.organism or getattr(parsed.variant, "organism", None),
            "genome_assembly": (
                parsed.sequence.genome_assembly or getattr(parsed.variant, "genome_assembly", None)
            ),
            "sequence_input": {
                **parsed.sequence.model_dump(),
                "can_map_variant_to_sequence": parsed.can_map_variant_to_sequence,
                "mapping_status": parsed.mapping_status,
                "mapping_message": parsed.mapping_message,
            },
            "variant_input": parsed.variant.model_dump(),
            "warnings": warnings,
        }

    def sequence_analysis(state: BioMindState) -> dict[str, Any]:
        seq_input = state.get("sequence_input") or {}
        cleaned_seq = seq_input.get("normalized_sequence") or seq_input.get("sequence")
        if not cleaned_seq:
            return {
                "branch_warnings_seq": ["No DNA sequence available for sequence analysis."],
                "branch_errors_seq": [],
            }

        warnings: list[str] = []
        errors: list[dict[str, Any]] = []
        seq_profile = analyze_dna_sequence(cleaned_seq)
        mapped_variant = _build_mapped_variant_alt_seq(
            cleaned_seq, seq_input, state.get("variant_input")
        )
        analysis: dict[str, Any] = {
            "sequence_length": seq_input.get("sequence_length", len(cleaned_seq)),
            "sequence_checksum": seq_input.get("checksum_sha256"),
            "sequence_format": seq_input.get("resolved_format") or seq_input.get("sequence_format"),
            "sequence_profile": seq_profile,
            "embedding_summary": None,
            "nt_embedding_summary": None,
            "model_consensus": None,
            "blast_result": None,
            "species_identification": None,
            "species_panel_result": None,
            "protein_analysis": None,
        }

        query_dnabert2_vec: list[float] | None = None
        query_nt_vec: list[float] | None = None

        # Kick off pure network I/O (EBI HMMER/UniProt + NCBI BLASTn) BEFORE GPU
        # encoders so network latency overlaps GPU inference cleanly.
        io_pool: ThreadPoolExecutor | None = None
        protein_future = None
        blast_future = None
        if deps.protein_adapter is not None or deps.blast_adapter is not None:
            io_pool = ThreadPoolExecutor(max_workers=2)
            if deps.protein_adapter is not None:
                protein_future = io_pool.submit(
                    deps.protein_adapter.analyze_dna_sequence, cleaned_seq
                )
            if deps.blast_adapter is not None:
                blast_future = io_pool.submit(
                    deps.blast_adapter.search_sequence, cleaned_seq
                )

        try:
            if deps.dna_encoder is not None:
                try:
                    emb = deps.dna_encoder.encode_sequence(
                        cleaned_seq, strand=seq_input.get("strand") or "+"
                    )
                    if getattr(emb, "pooled_embedding", None):
                        query_dnabert2_vec = list(emb.pooled_embedding)
                    d_perturb: dict[str, Any] | None = None
                    if mapped_variant and hasattr(deps.dna_encoder, "compare_ref_and_alt"):
                        try:
                            cmp_res = deps.dna_encoder.compare_ref_and_alt(
                                cleaned_seq,
                                mapped_variant["alt_sequence"],
                                strand=seq_input.get("strand") or "+",
                            )
                            d_perturb = build_variant_perturbation_dict(
                                ref_vec=list(cmp_res.reference.pooled_embedding),
                                alt_vec=list(cmp_res.alternate.pooled_embedding),
                                ref_base=mapped_variant["ref_base"],
                                alt_base=mapped_variant["alt_base"],
                                position_in_seq=mapped_variant["position_in_seq"],
                                genomic_label=mapped_variant["genomic_label"],
                            )
                        except Exception:
                            d_perturb = None
                    analysis["embedding_summary"] = summarize_dnabert2_output(
                        emb,
                        variant_perturbation=d_perturb,
                    )
                except Exception as error:
                    errors.append(
                        _error_record(
                            "sequence_analysis.dnabert2",
                            error,
                            retryable=False,
                            category="model_error",
                        )
                    )
                    warnings.append("DNABERT-2 embedding step failed and was skipped.")
            else:
                warnings.append("DNABERT-2 encoder was not configured; skipped DNA embedding.")

            if deps.nt_encoder is not None:
                try:
                    nt_emb = deps.nt_encoder.encode_sequence(cleaned_seq)
                    if getattr(nt_emb, "pooled_embedding", None):
                        query_nt_vec = list(nt_emb.pooled_embedding)
                    nt_perturb: dict[str, Any] | None = None
                    nt_mlm: dict[str, Any] | None = None
                    if mapped_variant and hasattr(deps.nt_encoder, "score_ref_and_alt"):
                        try:
                            nt_var = deps.nt_encoder.score_ref_and_alt(
                                cleaned_seq,
                                mapped_variant["alt_sequence"],
                                ref_base=mapped_variant["ref_base"],
                                alt_base=mapped_variant["alt_base"],
                                position_in_seq=mapped_variant["position_in_seq"],
                                genomic_label=mapped_variant["genomic_label"],
                            )
                            nt_perturb = nt_var.get("variant_perturbation")
                            nt_mlm = nt_var.get("masked_lm_signal")
                        except Exception:
                            nt_perturb = None
                            nt_mlm = None
                    analysis["nt_embedding_summary"] = summarize_nt500m_output(
                        nt_emb,
                        variant_perturbation=nt_perturb,
                        masked_lm_signal=nt_mlm,
                    )
                except Exception as error:
                    errors.append(
                        _error_record(
                            "sequence_analysis.nucleotide_transformer",
                            error,
                            retryable=False,
                            category="model_error",
                        )
                    )
                    warnings.append("Nucleotide Transformer embedding step failed and was skipped.")

            analysis["model_consensus"] = build_model_consensus(
                analysis.get("embedding_summary"),
                analysis.get("nt_embedding_summary"),
            )

            # Fast local species-aware DNABERT-S reference-panel lookup (never waits on NCBI)
            if deps.dnabert_s_encoder is not None and deps.species_panel is not None:
                try:
                    ds_emb = deps.dnabert_s_encoder.encode_sequence(cleaned_seq)
                    panel_res = deps.species_panel.classify(list(ds_emb.pooled_embedding))
                    analysis["species_panel_result"] = panel_res
                except Exception as error:
                    warnings.append(f"DNABERT-S species panel step failed and was skipped: {error}")

            # Collect overlapped EBI HMMER (Swiss-Prot) -> UniProt protein/domain/GO lookup
            if protein_future is not None:
                try:
                    analysis["protein_analysis"] = protein_future.result()
                except ExternalServiceError as error:
                    errors.append(
                        _error_record(
                            "sequence_analysis.protein_lookup",
                            error,
                            retryable=error.retryable,
                            category="external_service_error",
                        )
                    )
                    warnings.append(f"UniProt/HMMER protein lookup unavailable: {error}")
                except Exception as error:
                    warnings.append(f"UniProt/HMMER protein lookup skipped: {error}")

            # Collect overlapped NCBI BLASTn result, then run species concordance on main thread
            # so GPU encoders are never accessed concurrently from worker threads.
            if blast_future is not None:
                try:
                    blast = blast_future.result()
                    top = blast.top_confident_hit
                    analysis["blast_result"] = {
                        "status": blast.status,
                        "database": blast.database,
                        "database_version": blast.database_version,
                        "retrieved_at": blast.retrieved_at,
                        "request_id": blast.request_id,
                        "note": blast.note,
                        "top_confident_hit": (
                            {
                                "accession": top.accession,
                                "title": top.title,
                                "identity_pct": top.identity_pct,
                                "coverage_pct": top.coverage_pct,
                                "strand": top.strand,
                                "evalue": top.evalue,
                            }
                            if top is not None
                            else None
                        ),
                    }
                    if blast.status != "matched":
                        warnings.append(blast.note)
                    species_id = identify_species(
                        query_sequence=cleaned_seq,
                        blast_result=blast,
                        user_organism=seq_input.get("organism") or state.get("organism"),
                        taxonomy_adapter=deps.taxonomy_adapter,
                        dna_encoder=deps.dna_encoder,
                        query_dnabert2_vec=query_dnabert2_vec,
                        nt_encoder=deps.nt_encoder,
                        query_nt_vec=query_nt_vec,
                    )
                    analysis["species_identification"] = species_id
                    for w in species_id.get("warnings") or []:
                        warnings.append(w)
                except ExternalServiceError as error:
                    errors.append(
                        _error_record(
                            "sequence_analysis.blast",
                            error,
                            retryable=error.retryable,
                            category="external_service_error",
                        )
                    )
                    warnings.append(f"BLASTn lookup unavailable: {error}")
            else:
                warnings.append("BLASTn lookup was not configured; sequence was not identified.")
        finally:
            if io_pool is not None:
                io_pool.shutdown(wait=False, cancel_futures=True)

        return {
            "sequence_analysis": analysis,
            "branch_warnings_seq": warnings,
            "branch_errors_seq": errors,
        }

    def comparison_analysis(state: BioMindState) -> dict[str, Any]:
        items = list(state.get("comparison_input") or [])
        if len(items) < 2:
            return {
                "comparison_analysis": None,
                "branch_warnings_seq": ["At least 2 DNA sequences are required for comparison."],
                "branch_errors_seq": [],
            }

        warnings: list[str] = []
        errors: list[dict[str, Any]] = []

        comp = compare_dna_sequences(items)
        comp_dict = comp.to_dict()

        # Map checksum -> normalized DNA for deduplicated external lookups / embeddings
        norm_by_checksum: dict[str, str] = {}
        label_by_checksum: dict[str, str] = {}
        for item, detail in zip(items, comp.sequences):
            norm_seq = str(item.get("normalized_sequence") or item.get("sequence") or "")
            norm_by_checksum.setdefault(detail.checksum_sha256, norm_seq)
            label_by_checksum.setdefault(detail.checksum_sha256, detail.label)

        unique_checksums = list(norm_by_checksum.keys())

        # Run deduplicated NCBI BLASTn calls concurrently (bounded pool to respect NCBI rate limits),
        # while GPU encoders remain strictly on the main thread.
        blast_target_checksums = unique_checksums[:MAX_COMPARE_BLAST_UNIQUE]
        blast_futures: dict[str, Any] = {}
        blast_pool: ThreadPoolExecutor | None = None
        if deps.blast_adapter is not None and blast_target_checksums:
            max_blast_workers = min(3, len(blast_target_checksums))
            blast_pool = ThreadPoolExecutor(max_workers=max_blast_workers)
            for cs in blast_target_checksums:
                blast_futures[cs] = blast_pool.submit(
                    deps.blast_adapter.search_sequence, norm_by_checksum[cs]
                )

        try:
            # Optional deduplicated DNABERT-2 embeddings per unique sequence
            emb_by_checksum: dict[str, dict[str, Any]] = {}
            emb_vec_by_checksum: dict[str, list[float]] = {}
            if deps.dna_encoder is not None:
                for cs in unique_checksums[:MAX_COMPARE_EMBED_UNIQUE]:
                    seq_text = norm_by_checksum[cs]
                    try:
                        emb = deps.dna_encoder.encode_sequence(seq_text, strand="+")
                        emb_by_checksum[cs] = {
                            "model_id": emb.model_id,
                            "model_revision": emb.model_revision,
                            "embedding_dim": emb.embedding_dim,
                            "window_count": len(emb.windows),
                            "note": emb.note,
                        }
                        if getattr(emb, "pooled_embedding", None):
                            emb_vec_by_checksum[cs] = list(emb.pooled_embedding)
                    except Exception as error:
                        errors.append(
                            _error_record(
                                "comparison_analysis.dnabert2",
                                error,
                                retryable=False,
                                category="model_error",
                            )
                        )
                        warnings.append(
                            f"DNABERT-2 embedding failed for '{label_by_checksum[cs]}' and was skipped."
                        )
                if len(unique_checksums) > MAX_COMPARE_EMBED_UNIQUE:
                    warnings.append(
                        f"DNABERT-2 embeddings were computed for the first {MAX_COMPARE_EMBED_UNIQUE} "
                        f"unique sequences out of {len(unique_checksums)}."
                    )
            else:
                warnings.append("DNABERT-2 encoder was not configured; skipped DNA embedding comparison.")

            # Optional deduplicated NT-v2-500M embeddings per unique sequence (for species concordance)
            nt_vec_by_checksum: dict[str, list[float]] = {}
            if deps.nt_encoder is not None:
                for cs in blast_target_checksums:
                    try:
                        nt_emb = deps.nt_encoder.encode_sequence(norm_by_checksum[cs])
                        if getattr(nt_emb, "pooled_embedding", None):
                            nt_vec_by_checksum[cs] = list(nt_emb.pooled_embedding)
                    except Exception as error:
                        warnings.append(
                            f"NT-500M embedding failed for '{label_by_checksum[cs]}' and was skipped: {error}"
                        )

            # Collect parallel BLASTn results + run Species Identification in deterministic order
            blast_by_checksum: dict[str, dict[str, Any]] = {}
            species_by_checksum: dict[str, dict[str, Any]] = {}
            org_by_checksum: dict[str, str | None] = {}
            for item, detail in zip(items, comp.sequences):
                org_by_checksum.setdefault(detail.checksum_sha256, detail.organism)
            if deps.blast_adapter is not None:
                for cs in blast_target_checksums:
                    seq_text = norm_by_checksum[cs]
                    label = label_by_checksum[cs]
                    try:
                        blast = blast_futures[cs].result()
                        top = blast.top_confident_hit
                        blast_by_checksum[cs] = {
                            "status": blast.status,
                            "database": blast.database,
                            "database_version": blast.database_version,
                            "retrieved_at": blast.retrieved_at,
                            "request_id": blast.request_id,
                            "note": blast.note,
                            "top_confident_hit": (
                                {
                                    "accession": top.accession,
                                    "title": top.title,
                                    "identity_pct": top.identity_pct,
                                    "coverage_pct": top.coverage_pct,
                                    "strand": top.strand,
                                    "evalue": top.evalue,
                                }
                                if top is not None
                                else None
                            ),
                        }
                        if blast.status != "matched":
                            warnings.append(f"{label}: {blast.note}")
                        sp_id = identify_species(
                            query_sequence=seq_text,
                            blast_result=blast,
                            user_organism=org_by_checksum.get(cs),
                            taxonomy_adapter=deps.taxonomy_adapter,
                            dna_encoder=deps.dna_encoder,
                            query_dnabert2_vec=emb_vec_by_checksum.get(cs),
                            nt_encoder=deps.nt_encoder,
                            query_nt_vec=nt_vec_by_checksum.get(cs),
                            max_candidates=4,
                            max_embed_candidates=3,
                        )
                        species_by_checksum[cs] = sp_id
                        for w in sp_id.get("warnings") or []:
                            warnings.append(f"{label}: {w}")
                    except ExternalServiceError as error:
                        errors.append(
                            _error_record(
                                "comparison_analysis.blast",
                                error,
                                retryable=error.retryable,
                                category="external_service_error",
                            )
                        )
                        warnings.append(f"BLASTn lookup unavailable for '{label}': {error}")
                if len(unique_checksums) > MAX_COMPARE_BLAST_UNIQUE:
                    warnings.append(
                        f"NCBI BLASTn lookup was capped at {MAX_COMPARE_BLAST_UNIQUE} unique sequences "
                        f"(out of {len(unique_checksums)}) to avoid long external wait times."
                    )
            else:
                warnings.append(
                    "BLASTn lookup was not configured; individual sequences were not identified against NCBI."
                )
        finally:
            if blast_pool is not None:
                blast_pool.shutdown(wait=False, cancel_futures=True)

        # Attach per-sequence BLASTn & embedding summaries
        checksum_by_idx: dict[int, str] = {}
        for seq_entry in comp_dict["sequences"]:
            cs = seq_entry["checksum_sha256"]
            checksum_by_idx[seq_entry["index"]] = cs
            seq_entry["blast_result"] = blast_by_checksum.get(cs)
            seq_entry["embedding_summary"] = emb_by_checksum.get(cs)
            seq_entry["species_identification"] = species_by_checksum.get(cs)

        # Attach pairwise DNABERT-2 cosine similarity (computational signal only)
        for pair in comp_dict["pairwise"]:
            cs_a = checksum_by_idx.get(pair["index_a"], "")
            cs_b = checksum_by_idx.get(pair["index_b"], "")
            vec_a = emb_vec_by_checksum.get(cs_a)
            vec_b = emb_vec_by_checksum.get(cs_b)
            pair["dnabert2_cosine_similarity"] = (
                _cosine_similarity(vec_a, vec_b) if vec_a and vec_b else None
            )

        return {
            "comparison_analysis": comp_dict,
            "branch_warnings_seq": warnings,
            "branch_errors_seq": errors,
        }

    def variant_annotation(state: BioMindState) -> dict[str, Any]:
        var_input = state.get("variant_input") or {}
        if not var_input:
            return {
                "variant_annotations": [],
                "branch_warnings_var": ["No variant input available for annotation."],
                "branch_errors_var": [],
            }

        warnings: list[str] = []
        errors: list[dict[str, Any]] = []
        annotations: list[dict[str, Any]] = []

        rep = var_input.get("representation")
        assembly = var_input.get("genome_assembly") or state.get("genome_assembly")
        if not assembly:
            warnings.append(
                "No genome map version (genome_assembly) was supplied; skipped variant lookups "
                "instead of guessing GRCh37 or GRCh38."
            )
            return {
                "variant_annotations": [],
                "branch_warnings_var": warnings,
                "branch_errors_var": errors,
            }

        if rep not in {"rsid", "hgvs", "genomic"}:
            warnings.append(f"Unsupported variant representation: {rep!r}.")
            return {
                "variant_annotations": [],
                "branch_warnings_var": warnings,
                "branch_errors_var": errors,
            }

        def _fetch_ensembl():
            if rep == "rsid":
                return deps.variant_adapter.annotate_rsid(var_input["rsid"], genome_assembly=assembly)
            if rep == "hgvs":
                return deps.variant_adapter.annotate_hgvs(var_input["hgvs"], genome_assembly=assembly)
            return deps.variant_adapter.annotate_genomic_coordinate(
                chromosome=var_input["chromosome"],
                position=var_input["position"],
                reference_allele=var_input["reference_allele"],
                alternate_allele=var_input["alternate_allele"],
                genome_assembly=assembly,
            )

        def _fetch_clinvar():
            if rep == "rsid":
                return deps.clinvar_adapter.lookup_rsid(var_input["rsid"], genome_assembly=assembly)
            if rep == "hgvs":
                return deps.clinvar_adapter.lookup_hgvs(var_input["hgvs"], genome_assembly=assembly)
            return deps.clinvar_adapter.lookup_genomic_coordinate(
                chromosome=var_input["chromosome"],
                position=var_input["position"],
                genome_assembly=assembly,
            )

        def _fetch_gnomad():
            if rep == "genomic":
                return deps.gnomad_adapter.lookup_variant_id(
                    chromosome=var_input["chromosome"],
                    position=var_input["position"],
                    reference_allele=var_input["reference_allele"],
                    alternate_allele=var_input["alternate_allele"],
                    genome_assembly=assembly,
                )
            if rep == "rsid":
                return deps.gnomad_adapter.lookup_rsid(var_input["rsid"], genome_assembly=assembly)
            return None

        def _fetch_alphagenome():
            if rep == "genomic":
                return deps.alphagenome_adapter.score_grch38_variant(
                    chromosome=var_input["chromosome"],
                    position=var_input["position"],
                    reference_allele=var_input["reference_allele"],
                    alternate_allele=var_input["alternate_allele"],
                    genome_assembly=assembly,
                )
            return None

        # Dispatch independent variant database lookups concurrently (~2x faster).
        with ThreadPoolExecutor(max_workers=4) as pool:
            ens_fut = pool.submit(_fetch_ensembl) if deps.variant_adapter is not None else None
            cv_fut = pool.submit(_fetch_clinvar) if deps.clinvar_adapter is not None else None
            gn_fut = (
                pool.submit(_fetch_gnomad)
                if deps.gnomad_adapter is not None and rep in {"genomic", "rsid"}
                else None
            )
            ag_fut = (
                pool.submit(_fetch_alphagenome)
                if deps.alphagenome_adapter is not None and rep == "genomic"
                else None
            )

            if ens_fut is None:
                warnings.append("Variant lookup adapter was not configured; skipped Ensembl VEP.")
            else:
                try:
                    res = ens_fut.result()
                    entry = {
                        "status": res.status,
                        "input_identifier": res.input_identifier,
                        "source_name": res.source_name,
                        "source_url": res.source_url,
                        "genome_assembly": res.genome_assembly,
                        "chromosome": res.chromosome,
                        "start_position": res.start_position,
                        "end_position": res.end_position,
                        "allele_string": res.allele_string,
                        "most_severe_consequence": res.most_severe_consequence,
                        "has_conflicting_clinical_records": res.has_conflicting_clinical_records,
                        "retrieved_at": res.retrieved_at,
                        "note": res.note,
                        "transcript_consequences": [
                            {
                                "gene_symbol": tc.gene_symbol,
                                "gene_id": tc.gene_id,
                                "transcript_id": tc.transcript_id,
                                "consequence_terms": list(tc.consequence_terms),
                                "impact": tc.impact,
                                "hgvsc": tc.hgvsc,
                                "hgvsp": tc.hgvsp,
                            }
                            for tc in res.transcript_consequences
                        ],
                        "colocated_records": [
                            {
                                "identifier": cv.identifier,
                                "clinical_significances": list(cv.clinical_significances),
                                "allele_frequency": cv.allele_frequency,
                            }
                            for cv in res.colocated_records
                        ],
                    }
                    annotations.append(entry)
                    if res.status != "annotated":
                        warnings.append(res.note)
                    if res.has_conflicting_clinical_records:
                        warnings.append(
                            f"Conflicting clinical significance records exist for {res.input_identifier}."
                        )
                except ExternalServiceError as error:
                    errors.append(
                        _error_record(
                            "variant_annotation.ensembl",
                            error,
                            retryable=error.retryable,
                            category="external_service_error",
                        )
                    )
                    warnings.append(f"Ensembl VEP lookup unavailable: {error}")

            if cv_fut is not None:
                try:
                    cv_res = cv_fut.result()
                    if cv_res is not None:
                        annotations.append(
                            {
                                "status": cv_res.status,
                                "input_identifier": cv_res.input_identifier,
                                "source_name": cv_res.source_name,
                                "source_url": cv_res.source_url,
                                "genome_assembly": cv_res.genome_assembly or assembly,
                                "has_conflicting_clinical_records": cv_res.has_conflicting_clinical_records,
                                "retrieved_at": cv_res.retrieved_at,
                                "note": cv_res.note,
                                "clinvar_records": [
                                    {
                                        "variation_id": rec.variation_id,
                                        "accession": rec.accession,
                                        "title": rec.title,
                                        "genes": list(rec.genes),
                                        "clinical_significance": rec.clinical_significance,
                                        "review_status": rec.review_status,
                                        "review_stars": rec.review_stars,
                                        "has_conflict": rec.has_conflict,
                                        "last_evaluated": rec.last_evaluated,
                                        "traits": list(rec.traits),
                                        "source_url": rec.source_url,
                                    }
                                    for rec in cv_res.records
                                ],
                            }
                        )
                        if cv_res.status != "annotated":
                            warnings.append(cv_res.note)
                        if cv_res.has_conflicting_clinical_records:
                            warnings.append(
                                f"ClinVar reports conflicting interpretations for {cv_res.input_identifier}."
                            )
                except ExternalServiceError as error:
                    errors.append(
                        _error_record(
                            "variant_annotation.clinvar",
                            error,
                            retryable=error.retryable,
                            category="external_service_error",
                        )
                    )
                    warnings.append(f"ClinVar lookup unavailable: {error}")

            if gn_fut is not None:
                try:
                    gn_res = gn_fut.result()
                    if gn_res is not None:
                        annotations.append(
                            {
                                "status": gn_res.status,
                                "input_identifier": gn_res.input_identifier,
                                "variant_id": gn_res.variant_id,
                                "dataset": gn_res.dataset,
                                "source_name": gn_res.source_name,
                                "source_url": gn_res.source_url,
                                "genome_assembly": gn_res.genome_assembly,
                                "allele_count": gn_res.allele_count,
                                "allele_number": gn_res.allele_number,
                                "allele_frequency": gn_res.allele_frequency,
                                "homozygote_count": gn_res.homozygote_count,
                                "exome_af": gn_res.exome_af,
                                "genome_af": gn_res.genome_af,
                                "populations": [
                                    {
                                        "population_id": p.population_id,
                                        "allele_count": p.allele_count,
                                        "allele_number": p.allele_number,
                                        "allele_frequency": p.allele_frequency,
                                    }
                                    for p in gn_res.populations
                                ],
                                "has_conflicting_clinical_records": False,
                                "retrieved_at": gn_res.retrieved_at,
                                "note": gn_res.note,
                            }
                        )
                        if gn_res.status != "annotated":
                            warnings.append(gn_res.note)
                except ExternalServiceError as error:
                    errors.append(
                        _error_record(
                            "variant_annotation.gnomad",
                            error,
                            retryable=error.retryable,
                            category="external_service_error",
                        )
                    )
                    warnings.append(f"gnomAD lookup unavailable: {error}")

            if ag_fut is not None:
                try:
                    ag_res = ag_fut.result()
                    if ag_res is not None:
                        if ag_res.status == "annotated":
                            annotations.append(
                                {
                                    "status": ag_res.status,
                                    "input_identifier": ag_res.input_identifier,
                                    "source_name": ag_res.source_name,
                                    "source_url": ag_res.source_url,
                                    "genome_assembly": ag_res.genome_assembly,
                                    "scores": ag_res.scores,
                                    "has_conflicting_clinical_records": False,
                                    "retrieved_at": ag_res.retrieved_at,
                                    "note": ag_res.note,
                                }
                            )
                        elif ag_res.status in {"unsupported_assembly"}:
                            warnings.append(ag_res.note)
                except ExternalServiceError as error:
                    errors.append(
                        _error_record(
                            "variant_annotation.alphagenome",
                            error,
                            retryable=error.retryable,
                            category="external_service_error",
                        )
                    )
                    warnings.append(f"AlphaGenome API lookup unavailable: {error}")

        return {
            "variant_annotations": annotations,
            "branch_warnings_var": warnings,
            "branch_errors_var": errors,
        }

    def merge_branches(state: BioMindState) -> dict[str, Any]:
        warnings = list(state.get("warnings") or [])
        warnings.extend(state.get("branch_warnings_seq") or [])
        warnings.extend(state.get("branch_warnings_var") or [])

        errors = list(state.get("errors") or [])
        errors.extend(state.get("branch_errors_seq") or [])
        errors.extend(state.get("branch_errors_var") or [])

        # Deduplicate warnings while preserving order
        seen: set[str] = set()
        unique_warnings: list[str] = []
        for w in warnings:
            if w and w not in seen:
                seen.add(w)
                unique_warnings.append(w)

        return {"warnings": unique_warnings, "errors": errors}

    def research_planner(state: BioMindState) -> dict[str, Any]:
        subquestions: list[str] = []
        base_q = (state.get("research_question") or "").strip()
        if base_q:
            subquestions.append(base_q)

        # Only add entity-based queries from verified annotations or confident BLAST hits.
        for ann in state.get("variant_annotations") or []:
            if ann.get("status") != "annotated":
                continue
            ident = ann.get("input_identifier")
            genes = sorted(
                {
                    tc["gene_symbol"]
                    for tc in ann.get("transcript_consequences") or []
                    if tc.get("gene_symbol")
                }
            )
            if genes and ident:
                subquestions.append(f"{genes[0]} {ident} scientific evidence")
            elif ident:
                subquestions.append(f"{ident} genomic evidence")

        blast = (state.get("sequence_analysis") or {}).get("blast_result") or {}
        top_hit = blast.get("top_confident_hit") if blast.get("status") == "matched" else None
        if top_hit and top_hit.get("accession"):
            subquestions.append(f"{top_hit['accession']} {top_hit.get('title', '')[:80]}".strip())

        prot = (state.get("sequence_analysis") or {}).get("protein_analysis") or {}
        p_best = prot.get("best_match") if prot.get("status") == "matched" else None
        if p_best:
            g_sym = (p_best.get("gene_symbols") or [""])[0]
            p_name = p_best.get("protein_name") or ""
            org_name = p_best.get("organism_name") or ""
            query_bits = " ".join(x for x in (g_sym, org_name, p_name[:50]) if x).strip()
            if query_bits:
                subquestions.append(query_bits)

        comp = state.get("comparison_analysis") or {}
        seen_accs: set[str] = set()
        for seq_entry in comp.get("sequences") or []:
            s_blast = seq_entry.get("blast_result") or {}
            s_top = s_blast.get("top_confident_hit") if s_blast.get("status") == "matched" else None
            if s_top and s_top.get("accession") and s_top["accession"] not in seen_accs:
                seen_accs.add(s_top["accession"])
                subquestions.append(
                    f"{s_top['accession']} {s_top.get('title', '')[:80]}".strip()
                )

        limit = 5 if state.get("input_type") == "compare" else 3
        return {"research_subquestions": subquestions[:limit]}

    def literature_retrieval(state: BioMindState) -> dict[str, Any]:
        warnings = list(state.get("warnings") or [])
        if deps.retriever is None:
            warnings.append("No literature retriever was configured; no papers were searched.")
            return {"literature_candidates": [], "retrieved_evidence": [], "warnings": warnings}

        queries = state.get("research_subquestions") or [state.get("research_question", "")]
        dedup: dict[str, dict[str, Any]] = {}

        for query in queries:
            if not query.strip():
                continue
            raw_docs = (
                deps.retriever.invoke(query)
                if hasattr(deps.retriever, "invoke")
                else deps.retriever(query)
            )
            for raw in raw_docs or []:
                item = _normalize_doc_item(raw)
                meta = item["metadata"]
                key = str(
                    meta.get("chunk_id")
                    or f"{meta.get('source_key', 'unknown')}::{item['text'][:120]}"
                )
                dedup.setdefault(key, item)

        candidates = list(dedup.values())
        if not candidates:
            warnings.append("No literature evidence was available in the corpus for this query.")

        return {
            "literature_candidates": candidates,
            "retrieved_evidence": candidates,
            "warnings": warnings,
        }

    def reranking(state: BioMindState) -> dict[str, Any]:
        candidates = list(state.get("retrieved_evidence") or [])
        warnings = list(state.get("warnings") or [])
        if not candidates:
            return {"reranked_evidence": [], "warnings": warnings}

        subq_count = len(state.get("research_subquestions") or [])
        already_scored = (
            subq_count <= 1
            and all(c["metadata"].get("rerank_score") is not None for c in candidates)
        )
        if deps.reranker is not None and not already_scored:
            scores = deps.reranker.score(
                state.get("research_question", ""),
                [c["text"] for c in candidates],
            )
            rescored: list[dict[str, Any]] = []
            for item, score in zip(candidates, scores):
                new_meta = {**item["metadata"], "rerank_score": float(score)}
                rescored.append({"text": item["text"], "metadata": new_meta})
            rescored.sort(key=lambda c: -float(c["metadata"].get("rerank_score", -999.0)))
            candidates = rescored
        elif already_scored:
            candidates.sort(key=lambda c: -float(c["metadata"].get("rerank_score", -999.0)))

        top = candidates[: deps.top_k_evidence]
        top_score = top[0]["metadata"].get("rerank_score") if top else None
        if top_score is not None and float(top_score) < deps.min_rerank_score:
            warnings.append(
                "Retrieved passages had low relevance scores; treating literature support as weak."
            )

        return {"reranked_evidence": top, "warnings": warnings}

    def biological_interpretation(state: BioMindState) -> dict[str, Any]:
        db_facts: list[str] = []
        computed: list[str] = []
        lit_findings: list[str] = []
        citations: list[dict[str, Any]] = []

        seq_analysis = state.get("sequence_analysis")
        if seq_analysis:
            seq_prof = seq_analysis.get("sequence_profile") or {}
            if seq_prof.get("plain_language_summary"):
                computed.append(f"Sequence profile: {seq_prof['plain_language_summary']}")
            emb = seq_analysis.get("embedding_summary")
            if emb:
                d_headline = emb.get("headline") or ""
                d_stats = emb.get("embedding_stats") or {}
                bp_tok = emb.get("bp_per_token")
                tok_part = f", {bp_tok} bp/token" if bp_tok else ""
                shape_part = f", signal={d_stats.get('signal_shape')}" if d_stats.get("signal_shape") else ""
                norm_part = f", L2={d_stats.get('l2_norm')}" if d_stats.get("l2_norm") is not None else ""
                pert_part = ""
                if emb.get("variant_perturbation"):
                    vp = emb["variant_perturbation"]
                    pert_part = (
                        f", REF→ALT shift={vp['shift_tier']} "
                        f"(cos_dist={vp['cosine_distance']:.5f}, rel_L2={vp['relative_l2_pct']:.1f}%)"
                    )
                computed.append(
                    f"DNABERT-2 ({emb['model_id']}, {emb['embedding_dim']}-dim): "
                    f"{d_headline or 'encoded'} — {seq_analysis['sequence_length']} bp across "
                    f"{emb['window_count']} window(s){tok_part}{shape_part}{norm_part}{pert_part}. "
                    "Computational signal only; not a clinical score."
                )
            nt_emb = seq_analysis.get("nt_embedding_summary")
            if nt_emb:
                n_headline = nt_emb.get("headline") or ""
                n_stats = nt_emb.get("embedding_stats") or {}
                cov_pct = nt_emb.get("context_coverage_pct")
                cov_part = f" ({cov_pct:.0f}% 6-mer coverage)" if isinstance(cov_pct, (int, float)) else ""
                n_shape = f", signal={n_stats.get('signal_shape')}" if n_stats.get("signal_shape") else ""
                mlm_part = ""
                if nt_emb.get("masked_lm_signal"):
                    ms = nt_emb["masked_lm_signal"]
                    mlm_part = f", MLM ΔLLR={ms['llr_alt_minus_ref']:+.3f} ({ms['constraint_tier']})"
                n_pert_part = ""
                if nt_emb.get("variant_perturbation"):
                    nvp = nt_emb["variant_perturbation"]
                    n_pert_part = f", REF→ALT shift={nvp['shift_tier']} (cos_dist={nvp['cosine_distance']:.5f})"
                computed.append(
                    f"Nucleotide Transformer ({nt_emb['model_id']}, {nt_emb['embedding_dim']}-dim): "
                    f"{n_headline or 'encoded'} — {nt_emb['token_count']} tokens{cov_part}"
                    f"{' (truncated to window limit)' if nt_emb.get('truncated') else ''}"
                    f"{n_shape}{n_pert_part}{mlm_part}. Computational signal only; not a clinical score."
                )
            consensus = seq_analysis.get("model_consensus") or {}
            if consensus.get("models_compared", 0) >= 2:
                computed.append(
                    f"Cross-model check: {consensus['agreement_status']} — {consensus['agreement_note']}"
                )
            blast = seq_analysis.get("blast_result") or {}
            top = blast.get("top_confident_hit")
            if blast.get("status") == "matched" and top:
                db_facts.append(
                    f"NCBI BLASTn ({blast['database']}) matched {top['accession']} "
                    f"({top['identity_pct']}% identity, {top['coverage_pct']}% coverage, "
                    f"strand {top['strand']}): {top['title']}."
                )
            elif blast.get("status") in {"no_hits", "no_confident_match"}:
                computed.append(f"NCBI BLASTn status: {blast['status']}. {blast.get('note', '')}")

            sp_id = seq_analysis.get("species_identification") or {}
            if sp_id.get("status") in {"confirmed_species", "ambiguous_tie", "genus_or_close_relative"}:
                tax_bit = f" (taxid:{sp_id['detected_taxid']})" if sp_id.get("detected_taxid") else ""
                conc = sp_id.get("concordance") or {}
                conc_bit = f"; concordance: {conc.get('summary', '')}" if conc.get("summary") else ""
                db_facts.append(
                    f"Species identification ({sp_id['status']}, confidence={sp_id['confidence_level']}): "
                    f"{sp_id.get('detected_name')}{tax_bit} [rank={sp_id.get('detected_rank')}, "
                    f"source={sp_id.get('taxonomy_source')}]{conc_bit}"
                )
            elif sp_id.get("status") == "unidentified":
                computed.append(
                    "Species identification: unidentified — insufficient BLASTn/taxonomy evidence."
                )

            sp_panel = seq_analysis.get("species_panel_result") or {}
            if sp_panel.get("status") in {"panel_match", "ambiguous_panel_match"}:
                computed.append(
                    f"DNABERT-S curated panel ({sp_panel['status']}, "
                    f"{sp_panel.get('panel_species_count')} species): top match "
                    f"{sp_panel.get('top_species')} (cosine={sp_panel.get('top_similarity')}). "
                    "Reference-panel similarity only; not a full-database classification."
                )
            elif sp_panel.get("status") == "out_of_panel":
                computed.append(
                    f"DNABERT-S curated panel: out_of_panel (best cosine={sp_panel.get('top_similarity')} "
                    f"below threshold {sp_panel.get('min_similarity_threshold')})."
                )

            prot = seq_analysis.get("protein_analysis") or {}
            p_best = prot.get("best_match") if prot.get("status") == "matched" else None
            if p_best:
                genes_txt = ", ".join(p_best.get("gene_symbols") or []) or "unnamed gene"
                org_txt = p_best.get("organism_name") or "unknown organism"
                tax_txt = f" (taxid:{p_best['taxid']})" if p_best.get("taxid") else ""
                dom_txt = ", ".join(d["id"] for d in (p_best.get("domains") or [])[:4])
                dom_part = f"; domains: {dom_txt}" if dom_txt else ""
                db_facts.append(
                    f"UniProtKB/Swiss-Prot {p_best['uniprot_accession']} (via EBI HMMER frame "
                    f"{p_best['frame']}, e-value={p_best['evalue']:.2e}): {p_best.get('protein_name')} "
                    f"[{genes_txt}] in {org_txt}{tax_txt}{dom_part}."
                )

        comp_analysis = state.get("comparison_analysis")
        if comp_analysis:
            computed.append(f"Comparison verdict: {comp_analysis.get('summary_verdict', '')}")
            if comp_analysis.get("identical_groups"):
                group_desc = "; ".join(
                    " = ".join(g) if len(g) > 1 else f"{g[0]} (unique)"
                    for g in comp_analysis["identical_groups"]
                )
                computed.append(
                    f"Identity grouping ({comp_analysis['distinct_sequence_count']} unique "
                    f"out of {comp_analysis['sequence_count']} sequences): {group_desc}."
                )
            if comp_analysis.get("equal_length") and comp_analysis.get("conserved_columns_count") is not None:
                computed.append(
                    f"Equal-length column scan ({comp_analysis['length_min']} bp): "
                    f"{comp_analysis['conserved_columns_count']} conserved position(s) "
                    f"({comp_analysis['conserved_positions_pct']}%), "
                    f"{comp_analysis['variable_columns_count']} variable position(s)."
                )
            elif comp_analysis.get("length_min") is not None:
                computed.append(
                    f"Sequence lengths vary from {comp_analysis['length_min']} bp to "
                    f"{comp_analysis['length_max']} bp; GC% ranges from "
                    f"{comp_analysis['gc_min_pct']}% to {comp_analysis['gc_max_pct']}%."
                )
            if comp_analysis.get("shared_kmer_jaccard_pct") is not None:
                computed.append(
                    f"Shared k-mer Jaccard overlap across all sequences: "
                    f"{comp_analysis['shared_kmer_jaccard_pct']}%."
                )
            for seq_entry in comp_analysis.get("sequences") or []:
                bc = seq_entry.get("base_counts") or {}
                org_part = f", organism='{seq_entry['organism']}'" if seq_entry.get("organism") else ""
                computed.append(
                    f"DNA '{seq_entry['label']}' ({seq_entry['length']} bp{org_part}): "
                    f"GC={seq_entry['gc_content_pct']}%, AT={seq_entry['at_content_pct']}%, "
                    f"counts A={bc.get('A', 0)} C={bc.get('C', 0)} G={bc.get('G', 0)} "
                    f"T={bc.get('T', 0)} N={bc.get('N', 0)}, "
                    f"SHA-256={seq_entry['checksum_sha256'][:12]}."
                )
                s_blast = seq_entry.get("blast_result") or {}
                s_top = s_blast.get("top_confident_hit")
                if s_blast.get("status") == "matched" and s_top:
                    db_facts.append(
                        f"DNA '{seq_entry['label']}' — NCBI BLASTn ({s_blast['database']}) "
                        f"matched {s_top['accession']} ({s_top['identity_pct']}% identity, "
                        f"{s_top['coverage_pct']}% coverage, strand {s_top['strand']}): "
                        f"{s_top['title']}."
                    )
                elif s_blast.get("status") in {"no_hits", "no_confident_match"}:
                    computed.append(
                        f"DNA '{seq_entry['label']}' — NCBI BLASTn status: "
                        f"{s_blast['status']}. {s_blast.get('note', '')}"
                    )
                s_sp = seq_entry.get("species_identification") or {}
                if s_sp.get("status") in {"confirmed_species", "ambiguous_tie", "genus_or_close_relative"}:
                    s_tax = f" (taxid:{s_sp['detected_taxid']})" if s_sp.get("detected_taxid") else ""
                    s_conc = s_sp.get("concordance") or {}
                    db_facts.append(
                        f"DNA '{seq_entry['label']}' — Species ID ({s_sp['status']}, "
                        f"confidence={s_sp['confidence_level']}): {s_sp.get('detected_name')}{s_tax} "
                        f"[{s_conc.get('agreement_count', 0)}/{s_conc.get('method_count', 0)} methods concordant]."
                    )
            for pair in comp_analysis.get("pairwise") or []:
                emb_part = ""
                if pair.get("dnabert2_cosine_similarity") is not None:
                    emb_part = (
                        f", DNABERT-2 cosine similarity={pair['dnabert2_cosine_similarity']} "
                        "(model representation signal only, not evolutionary distance or disease score)"
                    )
                run = pair.get("longest_common_run")
                run_part = (
                    f", longest identical run={run['length']} bp"
                    if run and run.get("length")
                    else ""
                )
                computed.append(
                    f"Pair '{pair['label_a']}' vs '{pair['label_b']}' "
                    f"({pair['alignment_method']}): {pair['identity_pct']}% identity, "
                    f"k-mer Jaccard={pair['kmer_jaccard_pct']}%, "
                    f"matches={pair['matches']}, mismatches={pair['mismatches']}, "
                    f"gaps={pair['gaps']} (ins={pair['insertions_in_b']}, del={pair['deletions_in_b']}), "
                    f"length_diff={pair['length_diff']:+d} bp, GC_diff={pair['gc_diff_pct']:+.2f}%"
                    f"{run_part}{emb_part}."
                )

        for ann in state.get("variant_annotations") or []:
            if ann.get("status") != "annotated":
                continue
            source_name = ann.get("source_name", "Unknown source")

            if source_name == "AlphaGenome API (v2)":
                scores = ann.get("scores") or []
                sorted_scores = sorted(
                    (s for s in scores if isinstance(s.get("raw_score"), (int, float))),
                    key=lambda s: abs(float(s["raw_score"])),
                    reverse=True,
                )
                top_parts = [
                    f"{s.get('gene_name') or s.get('gene_id') or 'locus'} "
                    f"({s.get('output_type') or 'RNA_SEQ'} raw_score={float(s['raw_score']):+.4f})"
                    for s in sorted_scores[:3]
                ]
                detail = f"; top scores: {', '.join(top_parts)}" if top_parts else ""
                computed.append(
                    f"AlphaGenome v2 ({ann.get('input_identifier')}, GRCh38): returned "
                    f"{len(scores)} molecular/functional regulatory score row(s){detail} "
                    "(non-commercial research only, https://alphagenome.google/terms; "
                    "not a clinical diagnosis and not for ML training)."
                )
                continue

            if source_name == "ClinVar":
                for rec in ann.get("clinvar_records") or []:
                    acc = rec.get("accession") or rec.get("variation_id")
                    genes_cv = ", ".join(rec.get("genes") or []) or "no gene symbol"
                    cls_label = rec.get("clinical_significance") or "not reported"
                    stars = rec.get("review_stars", 0)
                    rstat = rec.get("review_status") or "review status not reported"
                    eval_dt = rec.get("last_evaluated") or "date unknown"
                    traits = ", ".join(rec.get("traits") or [])
                    trait_part = f"; traits: {traits}" if traits else ""
                    db_facts.append(
                        f"ClinVar {acc} ({genes_cv}; {ann.get('genome_assembly')}): "
                        f"{cls_label} ({stars}/4 review stars — {rstat}; "
                        f"last evaluated {eval_dt}{trait_part}; "
                        f"retrieved {ann.get('retrieved_at', 'unknown')})."
                    )
                continue

            if source_name == "gnomAD":
                af = ann.get("allele_frequency")
                af_str = f"{af:.6g}" if isinstance(af, (int, float)) else "not reported"
                ac = ann.get("allele_count")
                an = ann.get("allele_number")
                hom = ann.get("homozygote_count")
                pop_bits = [
                    f"{p['population_id']}={p['allele_frequency']:.4g}"
                    for p in (ann.get("populations") or [])[:4]
                    if isinstance(p.get("allele_frequency"), (int, float))
                ]
                pop_part = f"; top populations: {', '.join(pop_bits)}" if pop_bits else ""
                db_facts.append(
                    f"gnomAD {ann.get('dataset')} ({ann.get('variant_id') or ann.get('input_identifier')}; "
                    f"{ann.get('genome_assembly')}): overall AF={af_str} "
                    f"(AC={ac}, AN={an}, homozygotes={hom}{pop_part}; "
                    f"retrieved {ann.get('retrieved_at', 'unknown')}; rarity is not proof of pathogenicity)."
                )
                continue

            genes = sorted(
                {
                    tc["gene_symbol"]
                    for tc in ann.get("transcript_consequences") or []
                    if tc.get("gene_symbol")
                }
            )
            gene_text = ", ".join(genes) if genes else "no gene symbol reported"
            db_facts.append(
                f"{source_name} ({ann['genome_assembly']}) for {ann['input_identifier']}: "
                f"genes=[{gene_text}], consequence={ann.get('most_severe_consequence') or 'unknown'} "
                f"(retrieved {ann.get('retrieved_at', 'unknown')})."
            )
            for cv in ann.get("colocated_records") or []:
                if cv.get("clinical_significances"):
                    db_facts.append(
                        f"Co-located record {cv['identifier']} reported labels: "
                        f"{', '.join(cv['clinical_significances'])}."
                    )

        for idx, item in enumerate(state.get("reranked_evidence") or [], start=1):
            meta = item.get("metadata") or {}
            source_key = meta.get("source_key") or meta.get("source")
            snippet = item["text"][:280].strip()
            lit_findings.append(
                f"[{idx}] ({source_key or 'unknown source'}) {snippet}"
            )
            citations.append(
                {
                    "index": idx,
                    "source_key": source_key,
                    "section_title": meta.get("section_title"),
                    "page_start": meta.get("page_start"),
                    "doi": meta.get("doi"),
                    "pmid": meta.get("pmid"),
                    "rrf_score": meta.get("rrf_score"),
                    "rerank_score": meta.get("rerank_score"),
                }
            )

        # Common detail across ALL 4 modes: deterministic ABO/RhD & ISBT blood group detection.
        input_type = str(state.get("input_type") or "sequence")
        blood_group_result: dict[str, Any]
        updated_comp_analysis = comp_analysis
        if input_type == "compare" and comp_analysis:
            comp_raw_by_idx = {
                idx: str(item.get("normalized_sequence") or item.get("sequence") or "")
                for idx, item in enumerate(state.get("comparison_input") or [], start=1)
            }
            comp_entries = []
            for seq_entry in comp_analysis.get("sequences") or []:
                idx_val = seq_entry.get("index")
                comp_entries.append(
                    {
                        **seq_entry,
                        "normalized_sequence": comp_raw_by_idx.get(idx_val, ""),
                    }
                )
            blood_group_result, per_seq_bg = detect_blood_group_for_comparison(comp_entries)
            bg_by_idx = {item.get("index"): item for item in per_seq_bg}
            updated_comp_analysis = {
                **comp_analysis,
                "sequences": [
                    {**seq_entry, "blood_group_detection": bg_by_idx.get(seq_entry.get("index"))}
                    for seq_entry in comp_analysis.get("sequences") or []
                ],
            }
        else:
            seq_input = state.get("sequence_input") or {}
            cleaned_seq = seq_input.get("normalized_sequence") or seq_input.get("sequence")
            var_input = state.get("variant_input") or None
            alt_seq: str | None = None
            if cleaned_seq and var_input:
                mapped = _build_mapped_variant_alt_seq(str(cleaned_seq), seq_input, var_input)
                if mapped:
                    alt_seq = mapped["alt_sequence"]
            blood_group_result = detect_blood_group(
                input_type=input_type,
                sequence=str(cleaned_seq) if cleaned_seq else None,
                variant_input=var_input,
                genome_assembly=state.get("genome_assembly"),
                variant_annotations=list(state.get("variant_annotations") or []),
                blast_result=(seq_analysis or {}).get("blast_result"),
                protein_analysis=(seq_analysis or {}).get("protein_analysis"),
                alt_sequence=alt_seq,
            )

        bg_markers = ", ".join(sorted({m["rsid"] for m in blood_group_result.get("matched_markers") or []}))
        bg_marker_part = f" [markers: {bg_markers}]" if bg_markers else ""
        computed.append(
            f"Blood group detection ({blood_group_result['status']}, "
            f"confidence={blood_group_result['confidence_level']}): "
            f"ABO={blood_group_result['abo_call']}; RhD={blood_group_result['rhd_call']}"
            f"{bg_marker_part}. Research-support only; not clinical blood typing."
        )

        return {
            "database_annotated_facts": db_facts,
            "computed_results": computed,
            "literature_supported_findings": lit_findings,
            "citations": citations,
            "biological_findings": db_facts + lit_findings,
            "blood_group_detection": blood_group_result,
            "comparison_analysis": updated_comp_analysis,
        }

    def evidence_verification(state: BioMindState) -> dict[str, Any]:
        """Deterministic checks before report generation (not LLM self-checking)."""
        checks: list[VerificationCheck] = []
        warnings = list(state.get("warnings") or [])

        # 1. Source presence check for every citation
        citations = state.get("citations") or []
        missing_sources = [c for c in citations if not c.get("source_key")]
        if missing_sources:
            checks.append(
                VerificationCheck(
                    check_name="source_presence",
                    passed=False,
                    severity="error",
                    message=f"{len(missing_sources)} citation(s) are missing a source identifier.",
                )
            )
            warnings.append("One or more retrieved passages lacked a source name.")
        else:
            checks.append(
                VerificationCheck(
                    check_name="source_presence",
                    passed=True,
                    severity="info",
                    message="All citations have a source identifier.",
                )
            )

        # 2. Genome map version consistency check
        req_assembly = state.get("genome_assembly")
        mismatched_assemblies = [
            ann.get("genome_assembly")
            for ann in state.get("variant_annotations") or []
            if req_assembly and ann.get("genome_assembly") and ann.get("genome_assembly") != req_assembly
        ]
        if mismatched_assemblies:
            checks.append(
                VerificationCheck(
                    check_name="assembly_consistency",
                    passed=False,
                    severity="error",
                    message=(
                        f"Genome map mismatch: request used '{req_assembly}', "
                        f"annotation returned {mismatched_assemblies}."
                    ),
                )
            )
        else:
            checks.append(
                VerificationCheck(
                    check_name="assembly_consistency",
                    passed=True,
                    severity="info",
                    message="Genome map versions are consistent (or not applicable).",
                )
            )

        # 3. Combined reference-letter mismatch check
        seq_input = state.get("sequence_input") or {}
        if seq_input.get("mapping_status") == "ref_mismatch":
            checks.append(
                VerificationCheck(
                    check_name="reference_allele_consistency",
                    passed=False,
                    severity="error",
                    message=str(seq_input.get("mapping_message") or "Reference letter mismatch."),
                )
            )
        else:
            checks.append(
                VerificationCheck(
                    check_name="reference_allele_consistency",
                    passed=True,
                    severity="info",
                    message="No reference-letter mismatch detected.",
                )
            )

        # 4. Literature coverage & relevance check
        evidence = state.get("reranked_evidence") or []
        if not evidence:
            checks.append(
                VerificationCheck(
                    check_name="literature_coverage",
                    passed=False,
                    severity="warning",
                    message="No literature passages were retrieved; findings are unverified by papers.",
                )
            )
        else:
            top_score = evidence[0].get("metadata", {}).get("rerank_score")
            if top_score is not None and float(top_score) < deps.min_rerank_score:
                checks.append(
                    VerificationCheck(
                        check_name="literature_coverage",
                        passed=False,
                        severity="warning",
                        message=f"Top rerank score ({top_score:.3f}) is below threshold ({deps.min_rerank_score}).",
                    )
                )
            else:
                checks.append(
                    VerificationCheck(
                        check_name="literature_coverage",
                        passed=True,
                        severity="info",
                        message=f"{len(evidence)} source-attributed passage(s) available.",
                    )
                )

        # 5. Conflicting clinical submissions check
        has_conflict = any(
            ann.get("has_conflicting_clinical_records")
            for ann in state.get("variant_annotations") or []
        )
        if has_conflict:
            checks.append(
                VerificationCheck(
                    check_name="clinical_conflict_check",
                    passed=False,
                    severity="warning",
                    message="Conflicting clinical significance records were reported; do not pick one side.",
                )
            )

        # 6. Sequence identification check
        blast = (state.get("sequence_analysis") or {}).get("blast_result") or {}
        if blast.get("status") in {"no_hits", "no_confident_match"}:
            checks.append(
                VerificationCheck(
                    check_name="sequence_identification",
                    passed=False,
                    severity="warning",
                    message=f"Sequence could not be confidently matched ({blast['status']}).",
                )
            )

        sp_single = (state.get("sequence_analysis") or {}).get("species_identification") or {}
        if sp_single:
            ucheck = sp_single.get("user_organism_check") or {}
            if ucheck.get("status") == "mismatch":
                checks.append(
                    VerificationCheck(
                        check_name="species_mismatch_check",
                        passed=False,
                        severity="warning",
                        message=str(ucheck.get("message") or "User-entered species mismatch."),
                    )
                )
            if sp_single.get("status") == "ambiguous_tie":
                checks.append(
                    VerificationCheck(
                        check_name="species_lca_consensus",
                        passed=False,
                        severity="warning",
                        message=(
                            f"Top BLASTn hits tied across multiple species; reported LCA "
                            f"'{sp_single.get('detected_name')}' ({sp_single.get('detected_rank')})."
                        ),
                    )
                )
            elif sp_single.get("status") == "confirmed_species":
                conc = sp_single.get("concordance") or {}
                checks.append(
                    VerificationCheck(
                        check_name="species_lca_consensus",
                        passed=conc.get("status") != "discordant",
                        severity="warning" if conc.get("status") == "discordant" else "info",
                        message=str(conc.get("summary") or f"Species confirmed: {sp_single.get('detected_name')}."),
                    )
                )

        # 6b. Multi-sequence comparison integrity check
        comp_analysis = state.get("comparison_analysis") or {}
        if state.get("input_type") == "compare":
            if comp_analysis.get("sequence_count", 0) < 2:
                checks.append(
                    VerificationCheck(
                        check_name="sequence_comparison_integrity",
                        passed=False,
                        severity="error",
                        message="Comparison mode requires at least 2 validated DNA sequences.",
                    )
                )
            else:
                checks.append(
                    VerificationCheck(
                        check_name="sequence_comparison_integrity",
                        passed=True,
                        severity="info",
                        message=(
                            f"Compared {comp_analysis['sequence_count']} DNA sequences "
                            f"({len(comp_analysis.get('pairwise') or [])} pairwise comparison(s))."
                        ),
                    )
                )
            unmatched_labels = [
                s["label"]
                for s in comp_analysis.get("sequences") or []
                if (s.get("blast_result") or {}).get("status") in {"no_hits", "no_confident_match"}
            ]
            if unmatched_labels:
                checks.append(
                    VerificationCheck(
                        check_name="comparison_blast_identification",
                        passed=False,
                        severity="warning",
                        message=(
                            f"No confident NCBI BLASTn match found for: "
                            f"{', '.join(unmatched_labels)}."
                        ),
                    )
                )

        # 7. Unsupported gene-mention guard on pre-assembled findings
        verified_corpus = " ".join(
            [
                str(state.get("research_question", "")),
                " ".join(state.get("database_annotated_facts") or []),
                " ".join(item["text"] for item in evidence),
                str(state.get("raw_request") or ""),
            ]
        )
        verified_tokens = set(_GENE_TOKEN_RE.findall(verified_corpus))
        suspicious: list[str] = []
        for finding in state.get("biological_findings") or []:
            for token in _GENE_TOKEN_RE.findall(finding):
                if token not in _COMMON_NON_GENES and token not in verified_tokens:
                    suspicious.append(token)
        if suspicious:
            checks.append(
                VerificationCheck(
                    check_name="unsupported_claim_guard",
                    passed=False,
                    severity="warning",
                    message=f"Flagged unverified identifier(s) not present in sources: {sorted(set(suspicious))}.",
                )
            )

        verification_passed = all(c.passed for c in checks if c.severity == "error")
        return {
            "verification_results": [c.model_dump() for c in checks],
            "verification_passed": verification_passed,
            "warnings": warnings,
        }

    def report_generation(state: BioMindState) -> dict[str, Any]:
        db_facts = list(state.get("database_annotated_facts") or [])
        computed = list(state.get("computed_results") or [])
        lit_findings = list(state.get("literature_supported_findings") or [])
        limitations = list(state.get("warnings") or [])
        for err in state.get("errors") or []:
            limitations.append(f"Error in {err['stage']} ({err['category']}): {err['message']}")

        # Conservative, information-rich fallback when LLM is omitted or fails.
        is_partial = False
        seq_analysis = state.get("sequence_analysis") or {}
        seq_prof = seq_analysis.get("sequence_profile") or None
        dnabert_sum = seq_analysis.get("embedding_summary") or None
        nt_sum = seq_analysis.get("nt_embedding_summary") or None
        consensus = seq_analysis.get("model_consensus") or None
        blast_details = seq_analysis.get("blast_result") or None
        variant_anns = list(state.get("variant_annotations") or [])
        citations = list(state.get("citations") or [])
        checks_list = list(state.get("verification_results") or [])
        comp_analysis = state.get("comparison_analysis")

        model_insights = (
            {
                "dnabert2": dnabert_sum,
                "nucleotide_transformer": nt_sum,
                "consensus": consensus,
            }
            if (dnabert_sum or nt_sum)
            else None
        )

        # Compact KPI strip for the top of the dossier
        sp_panel_res = seq_analysis.get("species_panel_result")
        prot_res = seq_analysis.get("protein_analysis")
        active_models = [
            name
            for name, present in (
                ("DNABERT-2", bool(dnabert_sum)),
                ("DNABERT-S", bool(sp_panel_res)),
                ("NT-v2-500M", bool(nt_sum)),
                ("BGE-RAG", bool(deps.retriever is not None or citations)),
                ("AlphaGenome", any(a.get("source_name") == "AlphaGenome API (v2)" and a.get("status") == "annotated" for a in variant_anns)),
                ("Qwen3", deps.llm is not None),
            )
            if present
        ]
        annotated_sources = sum(1 for a in variant_anns if a.get("status") == "annotated")
        if blast_details and blast_details.get("status") == "matched":
            annotated_sources += 1
        if prot_res and prot_res.get("status") == "matched":
            annotated_sources += 1
        passed_checks = sum(1 for c in checks_list if c.get("passed"))
        bg_det = state.get("blood_group_detection") or {}
        executive_metrics = {
            "sequence_length_bp": seq_prof.get("length_bp") if seq_prof else None,
            "gc_content_pct": seq_prof.get("gc_content_pct") if seq_prof else None,
            "cpg_obs_exp_ratio": seq_prof.get("cpg_obs_exp_ratio") if seq_prof else None,
            "active_models": active_models,
            "active_model_count": len(active_models),
            "database_hit_count": annotated_sources,
            "citation_count": len(citations),
            "checks_passed": passed_checks,
            "checks_total": len(checks_list),
            "genome_assembly": state.get("genome_assembly"),
            "blood_group_status": bg_det.get("status"),
            "blood_group_abo_call": bg_det.get("abo_call"),
        }

        next_steps = _build_next_steps(
            input_type=state["input_type"],
            seq_analysis=seq_analysis or None,
            variant_annotations=variant_anns,
            citations=citations,
            verification_passed=bool(state.get("verification_passed", False)),
            warnings=limitations,
        )

        if comp_analysis:
            verdict = str(comp_analysis.get("summary_verdict") or "")
            base_parts = [verdict] if verdict else []
            if db_facts:
                base_parts.append(
                    "Confident NCBI BLASTn database matches were found for one or more sequences "
                    "(see Database-Annotated Facts)."
                )
            else:
                base_parts.append(
                    "No confident external database matches were available to confirm species or gene identity."
                )
            base_parts.append(
                "Computational alignment statistics and any DNABERT-2 embedding similarities are "
                "reported separately and should not be interpreted as clinical classifications."
            )
            interpretation = " ".join(base_parts)
        else:
            synth_parts: list[str] = []
            if seq_prof:
                synth_parts.append(f"Sequence Overview: {seq_prof['plain_language_summary']}")
            if dnabert_sum or nt_sum:
                m_bits: list[str] = []
                if dnabert_sum:
                    m_bits.append(f"DNABERT-2 reports '{dnabert_sum.get('headline', 'encoded')}'")
                if nt_sum:
                    m_bits.append(f"NT-v2-500M reports '{nt_sum.get('headline', 'encoded')}'")
                cons_txt = f" ({consensus['agreement_status']})" if consensus else ""
                synth_parts.append(f"DNA Model Signals{cons_txt}: {'; '.join(m_bits)}.")
            if db_facts:
                synth_parts.append(
                    f"Database Evidence: {len(db_facts)} verified fact(s) retrieved — "
                    + db_facts[0]
                )
            if bg_det:
                synth_parts.append(
                    f"Blood Group Detection ({bg_det.get('status')}): "
                    f"ABO={bg_det.get('abo_call')}; RhD={bg_det.get('rhd_call')}."
                )
            if lit_findings:
                synth_parts.append(
                    f"Literature Context: {len(lit_findings)} relevant passage(s) retrieved from the corpus "
                    "(see Literature Evidence cards and inline citation table)."
                )
            if not synth_parts:
                interpretation = (
                    "Available evidence is insufficient to draw a biological conclusion. "
                    "See the limitations list below for missing annotations or literature."
                )
            else:
                interpretation = "\n\n".join(synth_parts)

        if deps.llm is not None:
            prompt = (
                "Write a concrete, structured, plain-language genomics research synthesis using ONLY the facts below.\n"
                "Format cleanly with short labeled paragraphs (no markdown tables, max ~260 words):\n"
                "1. Key Takeaway: directly answer the research question based on verified evidence.\n"
                "2. Sequence & Model Translation: explain in plain language what the sequence properties (GC%, CpG, motifs, ORF) "
                "and the translated DNABERT-2 / NT-v2-500M signals indicate (e.g., tokenization grammar, latent energy shape, "
                "window homogeneity, REF->ALT shift, or MLM log-odds if present). Never output raw floating-point embedding vectors.\n"
                "3. Database & Literature Evidence: synthesize BLAST/VEP/ClinVar/gnomAD facts and cite literature snippets using [n].\n"
                "4. Key Caveat: state what remains uncertain or unconfirmed.\n\n"
                "Strict rules:\n"
                "- Do NOT invent genes, papers, pathways, or disease associations.\n"
                "- Never treat model signals as clinical diagnoses.\n"
                "- Do NOT contradict the deterministic Blood group detection status below (if status is 'marker_detected' or 'locus_matched', report the exact matched markers and allele signal — never claim 'no blood group markers were found').\n"
                "- Cite only snippet numbers [1]..[n] that actually exist below.\n\n"
                f"Question: {state.get('research_question', '')}\n"
                f"Blood group detection (deterministic panel): {bg_det.get('summary') if bg_det else 'Not run'} | status={bg_det.get('status')} | ABO={bg_det.get('abo_call')} | RhD={bg_det.get('rhd_call')}\n"
                f"Database facts: {_budget_list(db_facts, max_items=12, max_chars=2400)}\n"
                f"Computed results: {_budget_list(computed, max_items=14, max_chars=2600)}\n"
                f"Literature snippets: {_budget_list(lit_findings, max_items=8, max_chars=2400)}\n"
                f"Warnings/Limitations: {_budget_list(limitations, max_items=12, max_chars=1600)}\n"
            )
            try:
                gen = deps.llm.generate(prompt, max_new_tokens=deps.max_report_tokens)
                if gen.text:
                    interpretation = gen.text
                    # Post-generation check: catch fabricated [n] citation numbers.
                    max_cit = len(citations)
                    bad_cits = sorted(
                        {
                            int(m)
                            for m in _CITATION_BRACKET_RE.findall(interpretation)
                            if int(m) < 1 or int(m) > max_cit
                        }
                    )
                    if bad_cits:
                        msg = (
                            f"Post-generation check flagged out-of-range citation number(s) "
                            f"{bad_cits} (only 1..{max_cit} exist in retrieved evidence)."
                        )
                        limitations.append(msg)
                        checks_list.append(
                            VerificationCheck(
                                check_name="post_generation_citation_check",
                                passed=False,
                                severity="warning",
                                message=msg,
                            ).model_dump()
                        )
                if gen.is_truncated:
                    is_partial = True
                    limitations.append(
                        "Report generation hit the token limit and may be incomplete (marked partial)."
                    )
            except Exception as error:
                is_partial = True
                limitations.append(f"Language model generation failed ({type(error).__name__}); used safe summary.")

        # Keep KPI counts synchronized if post-generation checks were appended.
        executive_metrics["checks_passed"] = sum(1 for c in checks_list if c.get("passed"))
        executive_metrics["checks_total"] = len(checks_list)

        report = StructuredReport(
            research_id=state["research_id"],
            input_type=state["input_type"],
            research_question=state.get("research_question", ""),
            database_annotated_facts=db_facts,
            computed_results=computed,
            literature_supported_findings=lit_findings,
            interpretation=interpretation,
            uncertainty_and_limitations=limitations,
            citations=citations,
            comparison_data=comp_analysis,
            sequence_profile=seq_prof,
            model_insights=model_insights,
            blast_details=blast_details,
            species_identification=seq_analysis.get("species_identification"),
            species_panel_result=seq_analysis.get("species_panel_result"),
            protein_analysis=seq_analysis.get("protein_analysis"),
            blood_group_detection=state.get("blood_group_detection"),
            variant_details=variant_anns,
            verification_checks=checks_list,
            executive_metrics=executive_metrics,
            next_steps=next_steps,
            verification_passed=bool(state.get("verification_passed", False)),
            is_partial=is_partial,
        )
        return {"final_report": report.model_dump()}

    def error_handler(state: BioMindState) -> dict[str, Any]:
        errors = list(state.get("errors") or [])
        messages = [f"{e['stage']} ({e['category']}): {e['message']}" for e in errors]
        raw_req = state.get("raw_request") or {}
        raw_type = str(raw_req.get("input_type") or "").strip().lower()
        resolved_type = state.get("input_type") or (
            raw_type if raw_type in {"sequence", "variant", "combined", "compare"} else "sequence"
        )
        report = StructuredReport(
            research_id=state["research_id"],
            input_type=resolved_type,  # type: ignore[arg-type]
            research_question=state.get("research_question", ""),
            database_annotated_facts=[],
            computed_results=[],
            literature_supported_findings=[],
            interpretation=(
                "The research request could not be started because the input failed validation. "
                "Please fix the listed issues and try again."
            ),
            uncertainty_and_limitations=messages or ["Unknown validation failure."],
            citations=[],
            verification_passed=False,
            is_partial=True,
        )
        return {"final_report": report.model_dump(), "verification_passed": False}

    return {
        "input_validation": input_validation,
        "sequence_analysis": sequence_analysis,
        "variant_annotation": variant_annotation,
        "comparison_analysis": comparison_analysis,
        "merge_branches": merge_branches,
        "research_planner": research_planner,
        "literature_retrieval": literature_retrieval,
        "reranking": reranking,
        "biological_interpretation": biological_interpretation,
        "evidence_verification": evidence_verification,
        "report_generation": report_generation,
        "error_handler": error_handler,
    }
