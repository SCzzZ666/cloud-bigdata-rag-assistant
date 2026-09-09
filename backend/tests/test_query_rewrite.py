"""Unit tests for the query-rewrite path (real LLM rewrite + deterministic fallback)."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root for `rag`

from rag.agent.grader import rewrite_query, rewrite_query_with_llm
from rag.agent.nodes import query_rewriter_node
from rag.llm_client import MockLLMClient


class QueryRewriteTest(unittest.TestCase):
    def test_rewrite_query_fallback_collapses_whitespace(self):
        self.assertEqual(rewrite_query("  云计算  的  特征 是什么？  ", 1), "云计算 的 特征 是什么？")

    def test_rewrite_with_mock_client_degrades_to_original(self):
        # No API key -> MockLLMClient -> deterministic fallback, no LLM call.
        self.assertEqual(rewrite_query_with_llm("云计算特征是什么", MockLLMClient()), "云计算特征是什么")

    def test_query_rewriter_node_increments_retry_and_degrades(self):
        state = {"question": "云计算特征是什么？", "retry_count": 0, "model": "deepseek"}
        out = query_rewriter_node(state)
        self.assertEqual(out["retry_count"], 1)
        self.assertEqual(out["retrieval_grade"], "retry")
        self.assertEqual(out["rewritten_query"], "云计算特征是什么？")


if __name__ == "__main__":
    unittest.main()
