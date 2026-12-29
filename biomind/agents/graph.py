"""Stateful LangGraph workflow builder for BioMind (PostgreSQL checkpoints, no Redis)."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

from langgraph.graph import END, START, StateGraph

from biomind.agents.nodes import WorkflowDependencies, make_nodes
from biomind.agents.state import BioMindState


def _route_after_validation(state: BioMindState) -> str | list[str]:
    if state.get("errors"):
        return "error_handler"
    input_type = state.get("input_type")
    if input_type == "sequence":
        return "sequence_analysis"
    if input_type == "variant":
        return "variant_annotation"
    if input_type == "combined":
        # Independent branches run in parallel and join at merge_branches.
        return ["sequence_analysis", "variant_annotation"]
    if input_type == "compare":
        return "comparison_analysis"
    return "error_handler"


def build_biomind_graph(
    deps: WorkflowDependencies,
    *,
    checkpointer: Any = None,
) -> Any:
    """Compile the BioMind LangGraph workflow.

    Pass a PostgreSQL checkpointer in production (see create_postgres_checkpointer).
    Do NOT use Redis for LangGraph state or checkpoints.
    """
    nodes = make_nodes(deps)
    graph = StateGraph(BioMindState)

    for name, fn in nodes.items():
        graph.add_node(name, fn)

    graph.add_edge(START, "input_validation")
    graph.add_conditional_edges(
        "input_validation",
        _route_after_validation,
        {
            "error_handler": "error_handler",
            "sequence_analysis": "sequence_analysis",
            "variant_annotation": "variant_annotation",
            "comparison_analysis": "comparison_analysis",
        },
    )

    graph.add_edge("sequence_analysis", "merge_branches")
    graph.add_edge("variant_annotation", "merge_branches")
    graph.add_edge("comparison_analysis", "merge_branches")
    graph.add_edge("merge_branches", "research_planner")
    graph.add_edge("research_planner", "literature_retrieval")
    graph.add_edge("literature_retrieval", "reranking")
    graph.add_edge("reranking", "biological_interpretation")
    graph.add_edge("biological_interpretation", "evidence_verification")
    graph.add_edge("evidence_verification", "report_generation")
    graph.add_edge("report_generation", END)
    graph.add_edge("error_handler", END)

    return graph.compile(checkpointer=checkpointer)


@contextmanager
def create_postgres_checkpointer(database_url: str) -> Iterator[Any]:
    """Open a PostgreSQL-backed LangGraph checkpointer and ensure its tables exist.

    Uses PostgreSQL only (NO Redis). Requires DATABASE_URL pointing at Supabase/Postgres.
    """
    if not database_url or not database_url.strip():
        raise ValueError("database_url must be provided for PostgreSQL checkpointing.")

    from langgraph.checkpoint.postgres import PostgresSaver

    with PostgresSaver.from_conn_string(database_url.strip()) as saver:
        saver.setup()
        yield saver
