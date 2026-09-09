"""True LLM function-calling loop (Sprint 4 → real tool orchestration).

The deterministic graph in :mod:`rag.agent.graph` keeps working as the offline /
mock fallback. This module is the real-LLM path: it hands the tool registry
schemas to the model, executes whatever tools the model decides to call, feeds
the results back, and repeats until the model emits a final answer (bounded by
``max_tool_calls``).
"""

from __future__ import annotations

import json
from typing import Any, Optional

from rag.llm_client import LLMProviderUnavailableError
from rag.qa_chain import build_sources

SYSTEM_PROMPT = (
    "你是云计算与大数据课程的教学问答助手。"
    "你可以调用工具检索课程知识库、查看文档、查询统计或读写学习记忆。"
    "只有当知识库中有可靠依据时才给出结论；资料不足时明确拒答，不要编造课程资料外的内容。"
)

_FALLBACK_ANSWER = "抱歉，处理过程中出现问题，暂时无法生成回答。请稍后重试。"


def build_tool_schemas(tools: list[Any]) -> list[dict[str, Any]]:
    """Convert a list of ``BaseTool`` into OpenAI function-calling tool schemas."""
    schemas: list[dict[str, Any]] = []
    for tool in tools:
        meta = tool.schema_json()
        schemas.append(
            {
                "type": "function",
                "function": {
                    "name": meta["name"],
                    "description": meta["description"],
                    "parameters": meta["parameters"],
                },
            }
        )
    return schemas


def _execute_tool(
    tool: Any,
    arguments: dict[str, Any],
    *,
    session_id: Optional[str],
    user_id: Optional[str],
    agent_id: str,
) -> Any:
    """Execute one tool, injecting session/user identity where the schema needs it."""
    args = dict(arguments or {})
    fields = getattr(tool.args_schema, "model_fields", {}) or {}
    if "user_id" in fields and not args.get("user_id"):
        args["user_id"] = user_id or ""
    if "session_id" in fields and not args.get("session_id"):
        args["session_id"] = session_id or ""
    return tool.execute(session_id=session_id, user_id=user_id, agent_id=agent_id, **args)


def _tool_message(call_id: str, name: str, result: Any) -> dict[str, Any]:
    content = json.dumps(result.to_dict(), ensure_ascii=False, default=str)
    return {"role": "tool", "tool_call_id": call_id, "name": name, "content": content}


def run_tool_calling_loop(
    *,
    client: Any,
    tools: list[Any],
    question: str,
    system_prompt: str = SYSTEM_PROMPT,
    context_messages: Optional[list[dict[str, Any]]] = None,
    max_tool_calls: int = 5,
    session_id: Optional[str] = None,
    user_id: Optional[str] = None,
    agent_id: str = "edurag",
) -> dict[str, Any]:
    """Run a bounded LLM tool-calling loop and return an answer envelope.

    Returns ``{answer, sources, tool_calls, retrieved_items, error}``.
    """
    by_name = {tool.name: tool for tool in tools}
    tool_schemas = build_tool_schemas(tools)

    messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    messages.extend(context_messages or [])
    messages.append({"role": "user", "content": question})

    trace: list[dict[str, Any]] = []
    retrieved_items: list[dict[str, Any]] = []
    final_answer: Optional[str] = None
    error: Optional[str] = None

    for _ in range(max(1, int(max_tool_calls))):
        try:
            decision = client.chat_with_tools(messages, tools=tool_schemas)
        except LLMProviderUnavailableError as exc:
            error = f"llm_unavailable: {exc.__class__.__name__}"
            break
        except Exception as exc:  # pragma: no cover - defensive guard
            error = f"llm_error: {exc.__class__.__name__}"
            break

        tool_calls = list(decision.get("tool_calls") or [])
        finish_reason = str(decision.get("finish_reason") or "stop")
        content = str(decision.get("content") or "")

        if tool_calls and finish_reason == "tool_calls":
            assistant_calls = [
                {
                    "id": call.get("id") or f"call_{index}",
                    "type": "function",
                    "function": {
                        "name": call.get("name") or "",
                        "arguments": json.dumps(call.get("arguments") or {}, ensure_ascii=False),
                    },
                }
                for index, call in enumerate(tool_calls)
            ]
            messages.append({"role": "assistant", "content": content or None, "tool_calls": assistant_calls})

            for call in tool_calls:
                name = str(call.get("name") or "")
                arguments = dict(call.get("arguments") or {})
                tool = by_name.get(name)
                if tool is None:
                    result = {
                        "success": False,
                        "data": None,
                        "message": f"Unknown tool: {name}",
                        "error_code": "TOOL_NOT_FOUND",
                    }
                    trace.append({"name": name, "arguments": arguments, "result_summary": "unknown tool", "success": False})
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": call.get("id") or "call",
                            "name": name,
                            "content": json.dumps(result, ensure_ascii=False),
                        }
                    )
                    continue

                result = _execute_tool(tool, arguments, session_id=session_id, user_id=user_id, agent_id=agent_id)
                summary = result.message if hasattr(result, "message") else str(result)
                trace.append(
                    {
                        "name": name,
                        "arguments": arguments,
                        "result_summary": summary,
                        "success": bool(getattr(result, "success", True)),
                    }
                )
                if name == "search_course_knowledge" and getattr(result, "success", False):
                    data = getattr(result, "data", None) or {}
                    for item in data.get("items") or []:
                        retrieved_items.append(item)
                messages.append(_tool_message(call.get("id") or "call", name, result))
            continue

        final_answer = content.strip() or None
        if final_answer:
            break

    if final_answer is None:
        messages.append(
            {"role": "user", "content": "请基于上述工具结果，用中文简洁回答原始问题并说明来源；资料不足请明确拒答。"}
        )
        try:
            final_answer = str(client.chat(messages=messages, temperature=0.2, max_tokens=2048)).strip()
        except Exception as exc:  # pragma: no cover - defensive guard
            error = error or f"finalize_failed: {exc.__class__.__name__}"
            final_answer = _FALLBACK_ANSWER

    return {
        "answer": final_answer or _FALLBACK_ANSWER,
        "sources": build_sources(retrieved_items),
        "tool_calls": trace,
        "retrieved_items": retrieved_items,
        "error": error,
    }
