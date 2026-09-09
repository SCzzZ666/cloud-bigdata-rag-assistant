from __future__ import annotations

import hashlib
from typing import Any, Callable, Optional

from app.core.cache import cache_get_json, cache_set_json
from app.core.settings import settings
from app.memory import build_long_term_context, build_short_term_context, ensure_session, save_message, update_session_summary
from app.services.log_service import create_qa_log
from app.tools import ToolRegistry, get_registry
from rag.agent.function_calling import run_tool_calling_loop
from rag.agent.graph import run_agent
from rag.agent.state import AgentState, initial_state
from rag.embedding import EmbeddingProvider
from rag.hybrid_store import load_or_build_bm25
from rag.llm_client import get_llm_client
from rag.retriever import Retriever


class _HybridRetriever:
    """Reusable hybrid retriever that lazily loads FAISS + BM25 once."""

    def __init__(self, index_dir: str, model_path: str, mode: str) -> None:
        self.index_dir = index_dir
        self.provider = EmbeddingProvider(model_name=model_path, mode=mode)
        self._retriever: Optional[Retriever] = None

    def _ensure(self) -> Retriever:
        if self._retriever is None:
            retriever = Retriever(index_dir=self.index_dir, embedding_provider=self.provider)
            retriever.load()
            retriever.set_bm25(load_or_build_bm25(self.index_dir))
            self._retriever = retriever
        return self._retriever

    def retrieve(self, question: str, top_k: int = 5) -> list[dict[str, Any]]:
        cache_key = _retrieval_cache_key(question, top_k)
        cached = cache_get_json(cache_key)
        if cached is not None:
            return cached
        results = self._ensure().retrieve(question, top_k=top_k)
        cache_set_json(cache_key, results)
        return results


def _retrieval_cache_key(question: str, top_k: int) -> str:
    digest = hashlib.sha256((question or "").encode("utf-8")).hexdigest()[:16]
    return f"rag:retrieve:{digest}:{int(top_k)}"


_shared_retriever: Optional[_HybridRetriever] = None
_shared_registry: Optional[ToolRegistry] = None


def get_hybrid_retriever() -> _HybridRetriever:
    global _shared_retriever
    if _shared_retriever is None:
        _shared_retriever = _HybridRetriever(
            index_dir=settings.vector_store_dir,
            model_path=settings.rag_embedding_model_path,
            mode=settings.rag_embedding_mode,
        )
    return _shared_retriever


def get_tool_registry() -> ToolRegistry:
    global _shared_registry
    if _shared_registry is None:
        _shared_registry = get_registry()
    return _shared_registry


def _build_hybrid_fn() -> Callable[[str, int], list[dict[str, Any]]]:
    shared = get_hybrid_retriever()

    def hybrid_fn(question: str, top_k: int = 5) -> list[dict[str, Any]]:
        return shared.retrieve(question, top_k=top_k)

    return hybrid_fn


def _build_memory_context(question: str, session_id: str, user_id: Optional[str]) -> dict[str, Any]:
    return {
        "messages": build_short_term_context(session_id),
        "memory_context": build_long_term_context(user_id, question),
        "session_summary": None,
    }


def run_function_calling_query(
    question: str,
    *,
    session_id: str = "",
    user_id: Optional[str] = None,
    messages: Optional[list[dict[str, str]]] = None,
    model: str = "deepseek",
) -> dict[str, Any]:
    """Run the agent through a real LLM function-calling loop (the LLM decides tools)."""
    ensure_session(session_id, user_id)
    memory = _build_memory_context(question, session_id, user_id)
    registry = get_tool_registry()
    tools = registry.list_all()

    provider = "mock" if (model or "deepseek").lower() == "mock" else (model or "deepseek").lower()
    client = get_llm_client(provider)

    context_messages = list(messages or []) + list(memory["messages"])
    if memory["memory_context"]:
        context_messages.append(
            {
                "role": "system",
                "content": "相关长期记忆："
                + "；".join(item.get("content", "") for item in memory["memory_context"]),
            }
        )

    result = run_tool_calling_loop(
        client=client,
        tools=tools,
        question=question,
        context_messages=context_messages,
        max_tool_calls=settings.agent_max_tool_calls,
        session_id=session_id,
        user_id=user_id,
    )

    answer = str(result.get("answer") or "")
    sources = list(result.get("sources") or [])
    tool_calls = list(result.get("tool_calls") or [])

    try:
        create_qa_log(question=question, answer=answer, source_count=len(sources), model=model)
    except Exception:  # pragma: no cover - logging must never break the answer
        pass

    save_message(session_id, "user", question)
    save_message(session_id, "assistant", answer)
    update_session_summary(session_id, answer)

    return {
        "answer": answer,
        "sources": sources,
        "model": model,
        "intent": "knowledge_qa",
        "confidence": 1.0 if sources else 0.0,
        "retry_count": 0,
        "tool_calls": tool_calls,
        "error": result.get("error"),
        "memory_context": memory["memory_context"],
        "session_summary": memory["session_summary"],
    }


def run_agent_query(
    question: str,
    *,
    session_id: str = "",
    user_id: Optional[str] = None,
    messages: Optional[list[dict[str, str]]] = None,
    model: str = "deepseek",
    force_refresh: bool = False,
    use_function_calling: bool = True,
) -> dict[str, Any]:
    """Run the agent for one question and return the answer envelope.

    When a real LLM API key is configured, dispatch to the function-calling
    loop; otherwise fall back to the deterministic LangGraph graph (mock mode).
    """
    provider = "mock" if (model or "deepseek").lower() == "mock" else (model or "deepseek").lower()
    client = get_llm_client(provider)
    if use_function_calling and getattr(client, "mode", "mock") == "real":
        return run_function_calling_query(
            question,
            session_id=session_id,
            user_id=user_id,
            messages=messages,
            model=model,
        )

    ensure_session(session_id, user_id)
    memory = _build_memory_context(question, session_id, user_id)
    combined_messages = list(messages or []) + list(memory["messages"])
    if memory["memory_context"]:
        combined_messages.append(
            {
                "role": "system",
                "content": "相关长期记忆："
                + "；".join(item.get("content", "") for item in memory["memory_context"]),
            }
        )

    if force_refresh or (model or "").lower() == "mock":
        shared = get_hybrid_retriever()
        shared._retriever = None  # allow a fresh load in tests

    state: AgentState = initial_state(
        question=question,
        session_id=session_id,
        user_id=user_id,
        messages=combined_messages,
        model=model,
        max_tool_calls=settings.agent_max_tool_calls,
        max_retrieval_retries=settings.agent_max_retrieval_retries,
    )
    result = run_agent(_build_hybrid_fn(), state)

    sources = list(result.get("sources") or [])
    answer = str(result.get("answer") or "")
    try:
        create_qa_log(
            question=question,
            answer=answer,
            source_count=len(sources),
            model=str(result.get("model") or model),
        )
    except Exception:  # pragma: no cover - logging must never break the answer
        pass

    save_message(session_id, "user", question)
    save_message(session_id, "assistant", answer)
    update_session_summary(session_id, answer)

    return {
        "answer": answer,
        "sources": sources,
        "model": result.get("model") or model,
        "intent": result.get("intent") or "knowledge_qa",
        "confidence": float(result.get("confidence") or 0),
        "retry_count": int(result.get("retry_count") or 0),
        "tool_calls": result.get("tool_calls") or [],
        "error": result.get("error"),
        "memory_context": memory["memory_context"],
        "session_summary": memory["session_summary"],
    }