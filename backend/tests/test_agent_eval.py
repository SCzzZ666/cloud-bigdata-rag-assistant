"""Unit tests for the agent-level evaluation metrics (deterministic baselines)."""

import sys
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT))             # for `rag`
sys.path.insert(0, str(_REPO_ROOT / "scripts"))  # for `agent_eval`

import agent_eval as ae


def _runner(question: str, case: dict) -> dict:
    if not case.get("answerable", True):
        return {
            "answer": "根据当前知识库，无法找到足够可靠的资料来回答该问题。",
            "retrieved_contents": [],
            "tool_calls": [{"name": "search_course_knowledge"}],
        }
    return {
        "answer": "根据课程资料：按需自助服务；广泛网络访问。",
        "retrieved_contents": ["按需自助服务、广泛网络访问、资源池化"],
        "tool_calls": [{"name": "search_course_knowledge"}],
    }


class AgentEvalMetricsTest(unittest.TestCase):
    def test_is_refusal(self):
        self.assertTrue(ae.is_refusal("根据当前知识库，无法找到足够可靠的资料来回答该问题。"))
        self.assertFalse(ae.is_refusal("云计算有五个基本特征。"))

    def test_faithfulness_grounded_and_refusal(self):
        self.assertGreater(ae.faithfulness("云计算具有按需自助服务等特征。", ["云计算具有按需自助服务、广泛网络访问等特征。"]), 0.0)
        self.assertEqual(ae.faithfulness("根据当前知识库，无法回答。", []), 1.0)
        self.assertEqual(ae.faithfulness("", ["有内容"]), 0.0)

    def test_answer_relevance(self):
        self.assertGreater(ae.answer_relevance("MapReduce 分为 Map 和 Reduce 两个阶段。", "MapReduce 的阶段是什么？"), 0.0)

    def test_refusal_metrics_perfect(self):
        cases = [{"answerable": False}, {"answerable": True}]
        answers = ["根据当前知识库，无法回答。", "云计算有五个特征。"]
        m = ae.refusal_metrics(cases, answers)
        self.assertEqual(m["refusal_precision"], 1.0)
        self.assertEqual(m["refusal_recall"], 1.0)

    def test_tool_selection_accuracy(self):
        cases = [{"expected_tool": "get_document_list"}]
        traces = [[{"name": "search_course_knowledge"}, {"name": "get_document_list"}]]
        self.assertEqual(ae.tool_selection_accuracy(cases, traces)["tool_selection_accuracy"], 1.0)

    def test_evaluate_agent_end_to_end(self):
        cases = [
            {"id": "q1", "question": "云计算的五个基本特征是什么？", "question_type": "fact", "answerable": True, "expected_answer_keywords": ["按需自助服务"]},
            {"id": "q2", "question": "今天天气怎么样？", "question_type": "refusal", "answerable": False},
        ]
        report = ae.evaluate_agent(cases, _runner)
        self.assertEqual(report["metrics"]["count"], 2)
        self.assertEqual(report["metrics"]["refusal"]["refusal_precision"], 1.0)
        self.assertEqual(report["metrics"]["refusal"]["refusal_recall"], 1.0)


if __name__ == "__main__":
    unittest.main()
