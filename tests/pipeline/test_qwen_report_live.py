"""Real-model smoke test for LangGraph report generation using Qwen3-0.6B.

Run explicitly with:
    HF_HUB_OFFLINE=1 .venv/bin/python -m pytest tests/pipeline/test_qwen_report_live.py -m slow -v
"""

import pytest
from langchain_core.documents import Document

from biomind.agents import build_biomind_graph, make_initial_state
from biomind.agents.nodes import WorkflowDependencies
from biomind.models.dna import DnaBert2Encoder
from biomind.models.llm import QwenTextGenerator


class _StubRetriever:
    def invoke(self, query: str) -> list[Document]:
        return [
            Document(
                page_content=(
                    "Next-generation sequencing helps researchers read DNA regions quickly "
                    "and compare differences against reference genomes."
                ),
                metadata={
                    "chunk_id": 1,
                    "source_key": "paper1.pdf",
                    "section_title": "Abstract",
                    "page_start": 1,
                    "rerank_score": 1.2,
                },
            )
        ]


@pytest.mark.slow
def test_langgraph_sequence_flow_with_real_dnabert2_and_qwen() -> None:
    deps = WorkflowDependencies(
        dna_encoder=DnaBert2Encoder(),
        blast_adapter=None,  # explicitly omitted so workflow reports uncertainty
        retriever=_StubRetriever(),
        llm=QwenTextGenerator(),
        max_report_tokens=120,
    )
    app = build_biomind_graph(deps)
    out = app.invoke(
        make_initial_state(
            "BIO-LIVE-1",
            {
                "input_type": "sequence",
                "sequence": "ATGGAGGAGCCGCAGTCAGATCCTAGCGTCGAGCCCCCTCTGAGTCAGGA",
                "research_question": "What does the available evidence say about this DNA snippet?",
            },
        )
    )
    report = out["final_report"]
    assert report["input_type"] == "sequence"
    assert len(report["computed_results"]) == 1
    assert "768-dim" in report["computed_results"][0]
    assert len(report["interpretation"]) > 20
    assert any("not identified" in w.lower() or "not configured" in w.lower() for w in report["uncertainty_and_limitations"])
    assert "not a clinical diagnostic tool" in report["disclaimer"].lower()
