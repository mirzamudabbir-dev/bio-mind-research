"""Typed shared state and report schema for BioMind's LangGraph workflow.

Matches ANTIGRAVITY_BUILD_GUIDE.md Sections 1 and 8.3:
- Keeps database facts, computed results, literature findings, interpretation,
  and uncertainty/limitations clearly separated.
- Stores object references (not huge PDF/FASTA/VCF files) in graph state.
- Uses PostgreSQL for LangGraph checkpoints (NEVER Redis).
"""

from __future__ import annotations

from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field


class VerificationCheck(BaseModel):
    """One deterministic safety or evidence check run before report generation."""

    check_name: str
    passed: bool
    severity: Literal["info", "warning", "error"]
    message: str


class StructuredReport(BaseModel):
    """Final traceable BioMind research report (research-support only, not clinical)."""

    research_id: str
    input_type: Literal["sequence", "variant", "combined", "compare"]
    research_question: str
    database_annotated_facts: list[str] = Field(default_factory=list)
    computed_results: list[str] = Field(default_factory=list)
    literature_supported_findings: list[str] = Field(default_factory=list)
    interpretation: str
    uncertainty_and_limitations: list[str] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)
    comparison_data: dict[str, Any] | None = None
    sequence_profile: dict[str, Any] | None = None
    model_insights: dict[str, Any] | None = None
    blast_details: dict[str, Any] | None = None
    species_identification: dict[str, Any] | None = None
    species_panel_result: dict[str, Any] | None = None
    protein_analysis: dict[str, Any] | None = None
    blood_group_detection: dict[str, Any] | None = None
    variant_details: list[dict[str, Any]] = Field(default_factory=list)
    verification_checks: list[dict[str, Any]] = Field(default_factory=list)
    executive_metrics: dict[str, Any] | None = None
    next_steps: list[str] = Field(default_factory=list)
    verification_passed: bool = False
    is_partial: bool = False
    disclaimer: str = (
        "BioMind is a research-support tool, not a clinical diagnostic tool. "
        "Do not treat computational outputs or language model summaries as medical advice."
    )


class BioMindState(TypedDict, total=False):
    """Typed state passed between LangGraph nodes (persisted in Postgres)."""

    research_id: str
    raw_request: dict[str, Any]
    input_type: Literal["sequence", "variant", "combined", "compare"]
    research_question: str
    sequence_input: dict[str, Any] | None
    variant_input: dict[str, Any] | None
    comparison_input: list[dict[str, Any]] | None
    organism: str | None
    genome_assembly: str | None
    sequence_analysis: dict[str, Any] | None
    comparison_analysis: dict[str, Any] | None
    blood_group_detection: dict[str, Any] | None
    variant_annotations: list[dict[str, Any]]
    research_subquestions: list[str]
    literature_candidates: list[dict[str, Any]]
    retrieved_evidence: list[dict[str, Any]]
    reranked_evidence: list[dict[str, Any]]
    biological_findings: list[str]
    verification_results: list[dict[str, Any]]
    warnings: list[str]
    errors: list[dict[str, Any]]
    # Branch-local fields avoid write collisions during parallel combined runs.
    branch_warnings_seq: list[str]
    branch_errors_seq: list[dict[str, Any]]
    branch_warnings_var: list[str]
    branch_errors_var: list[dict[str, Any]]
    database_annotated_facts: list[str]
    computed_results: list[str]
    literature_supported_findings: list[str]
    citations: list[dict[str, Any]]
    verification_passed: bool
    final_report: dict[str, Any] | None


def make_initial_state(research_id: str, raw_request: dict[str, Any]) -> BioMindState:
    """Create a clean starting state for one LangGraph research run."""
    return BioMindState(
        research_id=research_id,
        raw_request=raw_request,
        research_question=str(raw_request.get("research_question", "")),
        sequence_input=None,
        variant_input=None,
        comparison_input=None,
        organism=None,
        genome_assembly=None,
        sequence_analysis=None,
        comparison_analysis=None,
        blood_group_detection=None,
        variant_annotations=[],
        research_subquestions=[],
        literature_candidates=[],
        retrieved_evidence=[],
        reranked_evidence=[],
        biological_findings=[],
        verification_results=[],
        warnings=[],
        errors=[],
        branch_warnings_seq=[],
        branch_errors_seq=[],
        branch_warnings_var=[],
        branch_errors_var=[],
        database_annotated_facts=[],
        computed_results=[],
        literature_supported_findings=[],
        citations=[],
        verification_passed=False,
        final_report=None,
    )
