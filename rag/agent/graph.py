"""LangGraph state graph for the EduRAG agent (Sprint 3).

Flow mirrors the plan:

    Router -> Planner -> ToolSelector -> Retriever
    -> RetrievalGrader --(rewrite)--> QueryRewriter -> Retriever
    -> AnswerGenerator -> CitationVerifier -> AnswerGrader -> Fallback

Loop budget comes from AgentState (max_tool_calls / max_retrieval_retries);
exceeding it routes to the fallback node which refuses with an explanation.
"""

from __future__ import annotations

from typing import Any, Callable

from langgraph.graph import END, START, StateGraph

from rag.agent.nodes import (
    answer_grader_node,
    answer_node,
    citation_verifier_node,
    fallback_node,
    planner_node,
    query_rewriter_node,
    retrieval_grader_node,
    retriever_node,
    router_node,
    tool_selector_node,
)
from rag.agent.state import AgentState


def _route_after_router(state: AgentState) -> str:
    return "answer" if state.get("intent") == "off_topic" else "planner"


def _route_after_grader(state: AgentState) -> str:
    grade = state.get("retrieval_grade")
    if grade == "rewrite":
        return "query_rewriter"
    if grade in {"relevant", "retry", "skip"}:
        return "answer"
    return "fallback"


def build_agent_graph(hybrid_fn: Callable[[str, int], list[dict[str, Any]]]) -> StateGraph:
    graph = StateGraph(AgentState)

    graph.add_node("router", router_node)
    graph.add_node("planner", planner_node)
    graph.add_node("tool_selector", tool_selector_node)
    graph.add_node("retriever", retriever_node(hybrid_fn))
    graph.add_node("retrieval_grader", retrieval_grader_node)
    graph.add_node("query_rewriter", query_rewriter_node)
    graph.add_node("answer", answer_node)
    graph.add_node("citation_verifier", citation_verifier_node)
    graph.add_node("answer_grader", answer_grader_node)
    graph.add_node("fallback", fallback_node)

    graph.add_edge(START, "router")
    graph.add_conditional_edges(
        "router",
        _route_after_router,
        {"planner": "planner", "answer": "answer"},
    )
    graph.add_edge("planner", "tool_selector")
    graph.add_edge("tool_selector", "retriever")
    graph.add_edge("retriever", "retrieval_grader")
    graph.add_conditional_edges(
        "retrieval_grader",
        _route_after_grader,
        {"answer": "answer", "fallback": "fallback", "query_rewriter": "query_rewriter"},
    )
    graph.add_edge("query_rewriter", "retriever")
    graph.add_edge("answer", "citation_verifier")
    graph.add_edge("citation_verifier", "answer_grader")
    graph.add_edge("answer_grader", END)
    graph.add_edge("fallback", END)

    return graph.compile()


def run_agent(hybrid_fn: Callable[[str, int], list[dict[str, Any]]], state: AgentState) -> dict[str, Any]:
    """Compile and run the agent graph for one question."""
    compiled = build_agent_graph(hybrid_fn)
    return compiled.invoke(state)


def draw_agent_graph(hybrid_fn: Callable[[str, int], list[dict[str, Any]]]) -> str:
    try:
        return build_agent_graph(hybrid_fn).get_graph().draw_mermaid()
    except Exception as exc:  # pragma: no cover - optional visualization helper
        return f"# mermaid unavailable: {exc}"