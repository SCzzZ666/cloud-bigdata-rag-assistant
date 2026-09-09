"""Unit tests for the real LLM function-calling loop (Sprint 4 extension).

These tests cover the deterministic building blocks without network access:
tool-schema construction, OpenAI / DashScope response parsing, and the bounded
tool-calling loop driven by a mock client + in-memory tools.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

# Redirect the database to a throwaway file before importing any app module,
# so tool-call logging never touches the developer's data/edurag.db.
_tmpdir = tempfile.TemporaryDirectory()
_tmproot = Path(_tmpdir.name)
os.environ["DATABASE_URL"] = f"sqlite:///{(_tmproot / 'test_edurag.db').as_posix()}"
os.environ["RAG_EMBEDDING_MODE"] = "mock"
os.environ["LLM_PROVIDER"] = "mock"

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/ for `app`
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root for `rag`

from pydantic import BaseModel, Field

from app.tools.base import BaseTool
from rag.agent.function_calling import build_tool_schemas, run_tool_calling_loop
from rag.llm_client import MockLLMClient, parse_dashscope_completion, parse_openai_completion


def tearDownModule():
    """Release the SQLite engine; the temp dir is cleaned at process exit."""
    from app.database import engine

    engine.dispose()


class EchoArgs(BaseModel):
    text: str = Field(..., description="要回显的文本")


class EchoTool(BaseTool):
    name = "echo"
    description = "回显输入文本"
    args_schema = EchoArgs

    def run(self, text: str):
        return {"echoed": text}


class SearchArgs(BaseModel):
    query: str = Field(..., description="查询问题")
    top_k: int = Field(default=5, ge=1, le=10)


class FakeSearchTool(BaseTool):
    name = "search_course_knowledge"
    description = "在课程知识库中检索相关片段"
    args_schema = SearchArgs

    def run(self, query: str, top_k: int):
        return {
            "items": [
                {
                    "chunk_id": "chunk_1",
                    "document_id": "doc_1",
                    "content": "云计算的五个基本特征。",
                    "score": 0.9,
                    "source": {"filename": "x.txt", "page": 1, "chunk_index": 1},
                }
            ],
            "total": 1,
        }


class _EchoClient(MockLLMClient):
    """First turn issues a tool call; once results arrive, emits a final answer."""

    def chat_with_tools(self, messages, tools, temperature=0.2, max_tokens=2048):
        has_tool = any(m.get("role") == "tool" for m in messages)
        if has_tool:
            return {"finish_reason": "stop", "content": "已完成回显。", "tool_calls": []}
        return {
            "finish_reason": "tool_calls",
            "content": "",
            "tool_calls": [{"id": "call_1", "name": "echo", "arguments": {"text": "hello"}}],
        }


class _SearchClient(MockLLMClient):
    """First turn calls the search tool; then answers based on the results."""

    def chat_with_tools(self, messages, tools, temperature=0.2, max_tokens=2048):
        has_tool = any(m.get("role") == "tool" for m in messages)
        if has_tool:
            return {"finish_reason": "stop", "content": "云计算具有五个基本特征。", "tool_calls": []}
        return {
            "finish_reason": "tool_calls",
            "content": "",
            "tool_calls": [{"id": "call_1", "name": "search_course_knowledge", "arguments": {"query": "云计算特征", "top_k": 5}}],
        }


class ToolSchemaTest(unittest.TestCase):
    def test_build_tool_schemas_openai_format(self):
        schemas = build_tool_schemas([EchoTool()])
        self.assertEqual(len(schemas), 1)
        self.assertEqual(schemas[0]["type"], "function")
        self.assertEqual(schemas[0]["function"]["name"], "echo")
        self.assertIn("parameters", schemas[0]["function"])


class ResponseParserTest(unittest.TestCase):
    def test_parse_openai_tool_call(self):
        payload = {
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {"name": "echo", "arguments": '{"text": "hi"}'},
                            }
                        ],
                    },
                }
            ]
        }
        decision = parse_openai_completion(payload)
        self.assertEqual(decision["finish_reason"], "tool_calls")
        self.assertEqual(decision["tool_calls"][0]["name"], "echo")
        self.assertEqual(decision["tool_calls"][0]["arguments"], {"text": "hi"})

    def test_parse_dashscope_tool_call(self):
        payload = {
            "output": {
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {
                            "role": "assistant",
                            "tool_calls": [
                                {"type": "function", "function": {"name": "echo", "arguments": '{"text": "x"}'}}
                            ],
                        },
                    }
                ]
            }
        }
        decision = parse_dashscope_completion(payload)
        self.assertEqual(decision["tool_calls"][0]["name"], "echo")


class ToolCallingLoopTest(unittest.TestCase):
    def test_loop_executes_tool_and_returns_answer(self):
        result = run_tool_calling_loop(
            client=_EchoClient(),
            tools=[EchoTool()],
            question="请回显 hello",
            max_tool_calls=3,
        )
        self.assertEqual(result["answer"], "已完成回显。")
        self.assertEqual(len(result["tool_calls"]), 1)
        self.assertEqual(result["tool_calls"][0]["name"], "echo")
        self.assertTrue(result["tool_calls"][0]["success"])
        self.assertEqual(result["sources"], [])

    def test_search_results_are_mapped_to_sources(self):
        result = run_tool_calling_loop(
            client=_SearchClient(),
            tools=[FakeSearchTool()],
            question="云计算的特征是什么？",
            max_tool_calls=3,
        )
        self.assertEqual(result["answer"], "云计算具有五个基本特征。")
        self.assertEqual(len(result["sources"]), 1)
        self.assertEqual(result["sources"][0]["filename"], "x.txt")
        self.assertEqual(len(result["retrieved_items"]), 1)


if __name__ == "__main__":
    unittest.main()
