"""Workflow nodes for BioMind's stateful LangGraph research pipeline.

Design rules:
- Keep deterministic checks in code (never ask an LLM alone to verify claims).
- Never invent gene identities, disease associations, or missing citations.
- Separate database facts, computed signals, literature evidence, interpretation,
  and uncertainty/limitations in every report.
- Treat external API failures as retryable errors separate from bad user input.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable

from pydantic import ValidationError

from biomind.agents.state import BioMindState, StructuredReport, VerificationCheck
from biomind.bioinformatics.errors import ExternalServiceError
from biomind.schemas import (
    CombinedRequest,
    ResearchRequestAdapter,
    SequenceRequest,
    VariantRequest,
)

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
    nt_encoder: Any = None
    blast_adapter: Any = None
    variant_adapter: Any = None
    clinvar_adapter: Any = None
    gnomad_adapter: Any = None
    alphagenome_adapter: Any = None
    retriever: Any = None
    reranker: Any = None
    llm: Any = None
    top_k_evidence: int = 5
    max_report_tokens: int = 320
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
        analysis: dict[str, Any] = {
            "sequence_length": seq_input.get("sequence_length", len(cleaned_seq)),
            "sequence_checksum": seq_input.get("checksum_sha256"),
            "sequence_format": seq_input.get("resolved_format") or seq_input.get("sequence_format"),
            "embedding_summary": None,
            "blast_result": None,
        }

        if deps.dna_encoder is not None:
            try:
                emb = deps.dna_encoder.encode_sequence(
                    cleaned_seq, strand=seq_input.get("strand") or "+"
                )
                analysis["embedding_summary"] = {
                    "model_id": emb.model_id,
                    "model_revision": emb.model_revision,
                    "embedding_dim": emb.embedding_dim,
                    "window_count": len(emb.windows),
                    "note": emb.note,
                }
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
                analysis["nt_embedding_summary"] = {
                    "model_id": nt_emb.model_id,
                    "model_revision": nt_emb.model_revision,
                    "embedding_dim": nt_emb.embedding_dim,
                    "token_count": nt_emb.token_count,
                    "truncated": nt_emb.truncated,
                    "note": nt_emb.note,
                }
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

        if deps.blast_adapter is not None:
            try:
                blast = deps.blast_adapter.search_sequence(cleaned_seq)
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

        return {
            "sequence_analysis": analysis,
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

        if deps.variant_adapter is None:
            warnings.append("Variant lookup adapter was not configured; skipped Ensembl VEP.")
        else:
            try:
                if rep == "rsid":
                    res = deps.variant_adapter.annotate_rsid(
                        var_input["rsid"], genome_assembly=assembly
                    )
                elif rep == "hgvs":
                    res = deps.variant_adapter.annotate_hgvs(
                        var_input["hgvs"], genome_assembly=assembly
                    )
                elif rep == "genomic":
                    res = deps.variant_adapter.annotate_genomic_coordinate(
                        chromosome=var_input["chromosome"],
                        position=var_input["position"],
                        reference_allele=var_input["reference_allele"],
                        alternate_allele=var_input["alternate_allele"],
                        genome_assembly=assembly,
                    )
                else:
                    warnings.append(f"Unsupported variant representation: {rep!r}.")
                    return {
                        "variant_annotations": [],
                        "branch_warnings_var": warnings,
                        "branch_errors_var": errors,
                    }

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

        # ClinVar lookup (review stars, clinical submissions, conflicts).
        if deps.clinvar_adapter is not None:
            try:
                if rep == "rsid":
                    cv_res = deps.clinvar_adapter.lookup_rsid(
                        var_input["rsid"], genome_assembly=assembly
                    )
                elif rep == "hgvs":
                    cv_res = deps.clinvar_adapter.lookup_hgvs(
                        var_input["hgvs"], genome_assembly=assembly
                    )
                elif rep == "genomic":
                    cv_res = deps.clinvar_adapter.lookup_genomic_coordinate(
                        chromosome=var_input["chromosome"],
                        position=var_input["position"],
                        genome_assembly=assembly,
                    )
                else:
                    cv_res = None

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

        # gnomAD lookup (population allele frequencies — never proof of pathogenicity).
        if deps.gnomad_adapter is not None:
            try:
                if rep == "genomic":
                    gn_res = deps.gnomad_adapter.lookup_variant_id(
                        chromosome=var_input["chromosome"],
                        position=var_input["position"],
                        reference_allele=var_input["reference_allele"],
                        alternate_allele=var_input["alternate_allele"],
                        genome_assembly=assembly,
                    )
                elif rep == "rsid":
                    gn_res = deps.gnomad_adapter.lookup_rsid(
                        var_input["rsid"], genome_assembly=assembly
                    )
                else:
                    gn_res = None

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

        # Optional AlphaGenome v2 regulatory signal (non-commercial research only, GRCh38 + API key required).
        if deps.alphagenome_adapter is not None and rep == "genomic":
            try:
                ag_res = deps.alphagenome_adapter.score_grch38_variant(
                    chromosome=var_input["chromosome"],
                    position=var_input["position"],
                    reference_allele=var_input["reference_allele"],
                    alternate_allele=var_input["alternate_allele"],
                    genome_assembly=assembly,
                )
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

        return {"research_subquestions": subquestions[:3]}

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

        already_scored = all(c["metadata"].get("rerank_score") is not None for c in candidates)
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
            emb = seq_analysis.get("embedding_summary")
            if emb:
                computed.append(
                    f"DNABERT-2 ({emb['model_id']}, {emb['embedding_dim']}-dim) encoded "
                    f"{seq_analysis['sequence_length']} nucleotides across {emb['window_count']} "
                    "token-safe window(s). Numerical representation only; not a disease score."
                )
            nt_emb = seq_analysis.get("nt_embedding_summary")
            if nt_emb:
                computed.append(
                    f"Nucleotide Transformer ({nt_emb['model_id']}, {nt_emb['embedding_dim']}-dim) "
                    f"encoded {nt_emb['token_count']} tokens"
                    f"{' (truncated to window limit)' if nt_emb.get('truncated') else ''}. "
                    "Numerical representation only; not a disease score."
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

        return {
            "database_annotated_facts": db_facts,
            "computed_results": computed,
            "literature_supported_findings": lit_findings,
            "citations": citations,
            "biological_findings": db_facts + lit_findings,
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

        # Conservative fallback when LLM is omitted or fails.
        is_partial = False
        if not db_facts and not lit_findings:
            interpretation = (
                "Available evidence is insufficient to draw a biological conclusion. "
                "See the limitations list below for missing annotations or literature."
            )
        else:
            interpretation = (
                "Summary assembled from verified database facts and retrieved passages only. "
                "Computational representations (such as DNABERT-2 vectors) are reported separately "
                "and are not interpreted as disease classifications."
            )

        if deps.llm is not None:
            prompt = (
                "Write a short, careful, plain-language research summary using ONLY the facts below.\n"
                "Rules:\n"
                "- Do not invent genes, papers, or disease causes.\n"
                "- Do not pretend to read DNABERT-2 vector numbers.\n"
                "- If evidence is weak or missing, clearly say so.\n\n"
                f"Question: {state.get('research_question', '')}\n"
                f"Database facts: {db_facts or ['None']}\n"
                f"Computed results: {computed or ['None']}\n"
                f"Literature snippets: {lit_findings or ['None']}\n"
                f"Warnings/Limitations: {limitations or ['None']}\n"
            )
            try:
                gen = deps.llm.generate(prompt, max_new_tokens=deps.max_report_tokens)
                if gen.text:
                    interpretation = gen.text
                if gen.is_truncated:
                    is_partial = True
                    limitations.append(
                        "Report generation hit the token limit and may be incomplete (marked partial)."
                    )
            except Exception as error:
                is_partial = True
                limitations.append(f"Language model generation failed ({type(error).__name__}); used safe summary.")

        report = StructuredReport(
            research_id=state["research_id"],
            input_type=state["input_type"],
            research_question=state.get("research_question", ""),
            database_annotated_facts=db_facts,
            computed_results=computed,
            literature_supported_findings=lit_findings,
            interpretation=interpretation,
            uncertainty_and_limitations=limitations,
            citations=list(state.get("citations") or []),
            verification_passed=bool(state.get("verification_passed", False)),
            is_partial=is_partial,
        )
        return {"final_report": report.model_dump()}

    def error_handler(state: BioMindState) -> dict[str, Any]:
        errors = list(state.get("errors") or [])
        messages = [f"{e['stage']} ({e['category']}): {e['message']}" for e in errors]
        report = StructuredReport(
            research_id=state["research_id"],
            input_type=state.get("input_type", "sequence"),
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
        "merge_branches": merge_branches,
        "research_planner": research_planner,
        "literature_retrieval": literature_retrieval,
        "reranking": reranking,
        "biological_interpretation": biological_interpretation,
        "evidence_verification": evidence_verification,
        "report_generation": report_generation,
        "error_handler": error_handler,
    }
