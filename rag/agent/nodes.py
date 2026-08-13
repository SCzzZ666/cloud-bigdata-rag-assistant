"""LangGraph node implementations for the EduRAG agent (Sprint 3).

Every node is a plain `(state: AgentState) -> dict` function so it can be wired
into a LangGraph StateGraph, invoked directly in tests, or wrapped later by the
Function-Calling registry (Sprint 4).
"""

from __future__ import annotations

from typing import Any, Callable

from rag.agent.grader import answer_grade, grade_retrieval, verify_citations
from rag.agent.router import build_plan, detect_intent, should_use_retrieval_tool
from rag.agent.state import AgentState
from rag.qa_chain import build_prompt, build_sources, refusal_answer


def _record_tool_call(state: AgentState, name: str, arguments: dict[str, Any], summary: str) -> AgentState:
    state = dict(state)
    tool_calls = list(state.get("tool_calls") or [])
    tool_calls.append({"name": name, "arguments": arguments, "result_summary": summary})
    state["tool_calls"] = tool_calls
    return state


def router_node(state: AgentState) -> dict[str, Any]:
    question = str(state.get("question") or "").strip()
    if not question:
        return {"intent": "off_topic", "answer": refusal_answer(question, model=state.get("model", "deepseek"))["answer"], "sources": [], "done": True}
    intent, _ = detect_intent(question)
    plan = build_plan(question, intent)
    return {"intent": intent, "task_plan": plan}


def planner_node(state: AgentState) -> dict[str, Any]:
    if state.get("task_plan"):
        return {}
    return {"task_plan": build_plan(state.get("question", ""), state.get("intent", "knowledge_qa"))}


def tool_selector_node(state: AgentState) -> dict[str, Any]:
    intent = state.get("intent", "knowledge_qa")
    if should_use_retrieval_tool(intent):
        return _record_tool_call(state, "search_course_knowledge", {"query": state.get("question", "")}, "决定调用课程知识检索工具")
    return _record_tool_call(state, "no_tool", {}, "当前意图无需工具")


def retriever_node(hybrid_fn: Callable[[str, int], list[dict[str, Any]]]) -> Callable[[AgentState], dict[str, Any]]:
    def _node(state: AgentState) -> dict[str, Any]:
        query = state.get("rewritten_query") or state.get("question") or ""
        try:
            results = hybrid_fn(query, top_k=6)
        except FileNotFoundError as exc:
            return {
                "error": str(exc),
                "retrieved_chunks": [],
                "retrieval_grade": "empty",
                "answer": refusal_answer(query, model=state.get("model", "deepseek"))["answer"],
                "sources": [],
                "done": True,
            }
        return _record_tool_call(
            dict(state),
            "search_course_knowledge",
            {"query": query, "top_k": 6},
            f"检索到 {len(results)} 个片段",
        ) | {"retrieved_chunks": results, "retrieval_grade": grade_retrieval(query, results)}
    return _node


def _rewrite_query(question: str, retry_count: int) -> str:
    if retry_count <= 0:
        return question
    return question


def retrieval_grader_node(state: AgentState) -> dict[str, Any]:
    grade = state.get("retrieval_grade", "skip")
    if grade == "relevant":
        return {"retrieval_grade": "relevant"}
    if grade == "empty":
        return {"done": True}
    if state.get("retry_count", 0) >= state.get("max_retrieval_retries", 2):
        return {
            "retrieval_grade": "exhausted",
            "answer": refusal_answer(state.get("question", ""), model=state.get("model", "deepseek"))["answer"],
            "sources": [],
            "confidence": 0.0,
            "done": True,
        }
    return {"retrieval_grade": "rewrite"}


def query_rewriter_node(state: AgentState) -> dict[str, Any]:
    retry_count = state.get("retry_count", 0) + 1
    rewritten = _rewrite_query(state.get("question", ""), retry_count)
    return {"rewritten_query": rewritten, "retry_count": retry_count, "retrieval_grade": "retry"}


def answer_node(state: AgentState) -> dict[str, Any]:
    question = state.get("question", "")
    results = state.get("retrieved_chunks") or []

    if state.get("intent") == "off_topic":
        return {
            "answer": refusal_answer(question, model=state.get("model", "deepseek"))["answer"],
            "sources": [],
            "confidence": 0.0,
            "done": True,
        }

    if not results:
        draft = refusal_answer(question, model=state.get("model", "deepseek"))
        return {"answer": draft["answer"], "sources": [], "done": True}

    from rag.qa_chain import generate_chat_answer

    try:
        payload = generate_chat_answer(
            question=question,
            retrieved_chunks=results,
            model=state.get("model", "deepseek"),
        )
    except Exception as exc:  # LLM provider unavailable or transient failure
        payload = refusal_answer(question, model=state.get("model", "deepseek"))
        payload["error"] = f"answer_llm_failed: {exc.__class__.__name__}"

    return {
        "answer": str(payload.get("answer") or ""),
        "sources": list(payload.get("sources") or []),
        "model": payload.get("model") or state.get("model", "deepseek"),
        "error": payload.get("error"),
    }


def citation_verifier_node(state: AgentState) -> dict[str, Any]:
    available = {str(item.get("chunk_id")) for item in state.get("retrieved_chunks") or []}
    verified = verify_citations(state.get("answer", ""), state.get("sources") or [], available)
    return {"citations_verified": verified, "confidence": (state.get("confidence") or 0) if verified else min(state.get("confidence") or 0, 0.6)}


def answer_grader_node(state: AgentState) -> dict[str, Any]:
    grade = answer_grade(state.get("answer", ""), state.get("sources") or [])
    return {"confidence": grade["confidence"]}


def fallback_node(state: AgentState) -> dict[str, Any]:
    answer = state.get("answer") or ""
    if not answer:
        answer = refusal_answer(state.get("question", ""), model=state.get("model", "deepseek"))["answer"]
    return {"answer": answer, "sources": state.get("sources") or [], "done": True}