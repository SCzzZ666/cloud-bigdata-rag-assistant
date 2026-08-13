"""Agent state contract for the EduRAG agent (Sprint 3).

Follows the plan's `AgentState` field names so later sprints (memory, trace,
evaluation) can extend it without changing the node contracts.
"""

from __future__ import annotations

from typing import Any, Optional, TypedDict


class AgentState(TypedDict, total=False):
    # identity
    agent_id: str
    session_id: str
    user_id: Optional[str]

    # question & understanding
    question: str
    intent: str
    task_plan: list[dict[str, Any]]

    # conversation context
    messages: list[dict[str, str]]

    # retrieval
    retrieved_chunks: list[dict[str, Any]]
    retrieval_grade: str
    rewritten_query: Optional[str]
    retry_count: int

    # tools
    selected_tools: list[str]
    tool_registry: Any
    tool_calls: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]

    # answer pipeline
    answer: str
    sources: list[dict[str, Any]]
    model: str
    confidence: float
    error: Optional[str]
    citations_verified: bool

    # memory (filled by later sprints)
    memory_context: list[dict[str, Any]]

    # loop budget
    max_tool_calls: int
    max_retrieval_retries: int
    done: bool


def initial_state(
    question: str,
    *,
    session_id: str = "",
    user_id: Optional[str] = None,
    messages: Optional[list[dict[str, str]]] = None,
    max_tool_calls: int = 5,
    max_retrieval_retries: int = 2,
    model: str = "deepseek",
) -> AgentState:
    return {
        "agent_id": "edurag-langgraph-v1",
        "session_id": session_id,
        "user_id": user_id,
        "question": (question or "").strip(),
        "intent": "knowledge_qa",
        "task_plan": [],
        "messages": messages or [],
        "retrieved_chunks": [],
        "retrieval_grade": "skip",
        "rewritten_query": None,
        "retry_count": 0,
        "selected_tools": [],
        "tool_registry": None,
        "tool_calls": [],
        "tool_results": [],
        "answer": "",
        "sources": [],
        "model": model,
        "confidence": 0.0,
        "error": None,
        "citations_verified": False,
        "memory_context": [],
        "max_tool_calls": max_tool_calls,
        "max_retrieval_retries": max_retrieval_retries,
        "done": False,
    }


class ToolCallRecord(TypedDict):
    name: str
    arguments: dict[str, Any]
    result_summary: str


class AgentResult(TypedDict):
    answer: str
    sources: list[dict[str, Any]]
    model: str
    intent: str
    trace: dict[str, Any]
    error: Optional[str]