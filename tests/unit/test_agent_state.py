"""Unit tests for LangGraph shared state and StructuredReport schema."""

from biomind.agents import StructuredReport, VerificationCheck, make_initial_state


def test_make_initial_state_defaults_are_clean() -> None:
    state = make_initial_state("BIO-001", {"input_type": "sequence", "research_question": "What is this?"})
    assert state["research_id"] == "BIO-001"
    assert state["research_question"] == "What is this?"
    assert state["variant_annotations"] == []
    assert state["errors"] == []
    assert state["final_report"] is None


def test_structured_report_separates_sections_and_has_disclaimer() -> None:
    check = VerificationCheck(
        check_name="source_presence",
        passed=True,
        severity="info",
        message="All cited items have source names.",
    )
    report = StructuredReport(
        research_id="BIO-002",
        input_type="variant",
        research_question="What is known about rs121912651?",
        database_annotated_facts=["Ensembl VEP reported gene TP53 (GRCh38)."],
        computed_results=["No DNA sequence comparison was run."],
        literature_supported_findings=[],
        interpretation="Evidence is limited to database metadata only.",
        uncertainty_and_limitations=["No supporting literature passages were retrieved."],
        verification_passed=check.passed,
    )
    assert report.verification_passed is True
    assert report.is_partial is False
    assert "not a clinical diagnostic tool" in report.disclaimer.lower()
