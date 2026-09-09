"""Agent-level evaluation (Sprint 4 → answer / refusal / tool metrics).

Metrics computed here:
    faithfulness          Does the answer stay grounded in retrieved chunks?
    answer_relevance      Does the answer address the question?
    refusal precision / recall  Does the agent refuse only when it should?
    tool_selection_accuracy     Does the agent call the expected tool?

These are deterministic lexical baselines so they can run offline and be unit
tested. They are NOT a substitute for LLM-as-judge (RAGAS-style); when a real
LLM is configured, swap the heuristics in ``evaluate_agent`` for a judge call.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Callable

# Allow ``rag`` imports whether this file is run as a script or a module.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rag.text_splitter import tokenize_for_bm25  # noqa: E402

REFUSAL_MARKERS = ("无法", "没有足够", "不能", "找不到", "无依据", "没有可靠", "无法找到", "不足")

DEFAULT_CASES = Path("docs/evaluation/agent_eval_cases.json")
DEFAULT_OUTPUT = Path("docs/evaluation/agent_eval_results.json")


def is_refusal(answer: str) -> bool:
    answer = str(answer or "").strip()
    return bool(answer) and any(marker in answer for marker in REFUSAL_MARKERS)


def faithfulness(answer: str, retrieved_contents: list[str]) -> float:
    """Fraction of answer content tokens grounded in the retrieved chunks."""
    answer = str(answer or "").strip()
    contents = " ".join(str(c) for c in (retrieved_contents or []))
    if not answer:
        return 0.0
    if is_refusal(answer):
        return 1.0 if not contents.strip() else 0.5
    if not contents.strip():
        return 0.0
    answer_tokens = set(tokenize_for_bm25(answer))
    content_tokens = set(tokenize_for_bm25(contents))
    if not answer_tokens:
        return 0.0
    return len(answer_tokens & content_tokens) / len(answer_tokens)


def answer_relevance(answer: str, question: str) -> float:
    """Fraction of question tokens covered by the answer."""
    question_tokens = set(tokenize_for_bm25(question))
    answer_tokens = set(tokenize_for_bm25(answer))
    if not question_tokens or not answer_tokens:
        return 0.0
    return len(question_tokens & answer_tokens) / len(question_tokens)


def refusal_metrics(cases: list[dict], answers: list[str]) -> dict[str, Any]:
    tp = fp = fn = tn = 0
    for case, answer in zip(cases, answers):
        expected_refusal = not bool(case.get("answerable", True))
        predicted_refusal = is_refusal(answer)
        if expected_refusal and predicted_refusal:
            tp += 1
        elif expected_refusal and not predicted_refusal:
            fn += 1
        elif not expected_refusal and predicted_refusal:
            fp += 1
        else:
            tn += 1
    return {
        "refusal_precision": round(tp / (tp + fp), 4) if (tp + fp) else 0.0,
        "refusal_recall": round(tp / (tp + fn), 4) if (tp + fn) else 0.0,
        "confusion": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
    }


def tool_selection_accuracy(cases: list[dict], traces: list[list[dict]]) -> dict[str, Any]:
    total = correct = 0
    for case, trace in zip(cases, traces):
        expected = case.get("expected_tool")
        if not expected:
            continue
        total += 1
        called = {tc.get("name") for tc in (trace or [])}
        if expected in called:
            correct += 1
    return {
        "tool_selection_accuracy": round(correct / total, 4) if total else None,
        "total": total,
        "correct": correct,
    }


def evaluate_agent(
    cases: list[dict],
    runner: Callable[[str, dict], dict],
) -> dict[str, Any]:
    """Run ``runner`` over ``cases`` and aggregate all agent-level metrics."""
    rows: list[dict[str, Any]] = []
    answers: list[str] = []
    traces: list[list[dict]] = []
    for case in cases:
        out = runner(case["question"], case)
        answer = str(out.get("answer") or "")
        retrieved = out.get("retrieved_contents") or []
        trace = out.get("tool_calls") or []
        answers.append(answer)
        traces.append(trace)
        rows.append(
            {
                "id": case.get("id"),
                "question": case["question"],
                "question_type": case.get("question_type"),
                "answerable": bool(case.get("answerable", True)),
                "answer": answer,
                "is_refusal": is_refusal(answer),
                "faithfulness": round(faithfulness(answer, retrieved), 4),
                "answer_relevance": round(answer_relevance(answer, case["question"]), 4),
            }
        )

    metrics = {
        "count": len(cases),
        "mean_faithfulness": round(sum(r["faithfulness"] for r in rows) / len(rows), 4) if rows else 0.0,
        "mean_answer_relevance": round(sum(r["answer_relevance"] for r in rows) / len(rows), 4) if rows else 0.0,
        "refusal": refusal_metrics(cases, answers),
        "tool_selection": tool_selection_accuracy(cases, traces),
    }
    return {"metrics": metrics, "rows": rows}


def _mock_runner(question: str, case: dict) -> dict[str, Any]:
    """Deterministic mock runner used to exercise the metric pipeline offline."""
    if not bool(case.get("answerable", True)):
        return {
            "answer": "根据当前知识库，无法找到足够可靠的资料来回答该问题。",
            "retrieved_contents": [],
            "tool_calls": [{"name": "search_course_knowledge"}],
        }
    keywords = case.get("expected_answer_keywords") or []
    trace = [{"name": "search_course_knowledge"}]
    if case.get("expected_tool"):
        trace.append({"name": case["expected_tool"]})
    answer = "根据课程资料：" + "；".join(keywords) if keywords else "根据课程资料，相关内容已在上文说明。"
    retrieved = [" ".join(keywords)] if keywords else ["课程资料片段"]
    return {"answer": answer, "retrieved_contents": retrieved, "tool_calls": trace}


def main() -> None:
    cases_path = Path(DEFAULT_CASES)
    payload = json.loads(cases_path.read_text(encoding="utf-8"))
    cases = payload.get("cases") if isinstance(payload, dict) else payload

    report = evaluate_agent(cases, _mock_runner)
    report["engine"] = "deterministic_heuristic"
    report["note"] = "确定性启发式基线；真实 Faithfulness/Answer Relevance 需接入 LLM-as-judge 与真实索引。"

    output = Path(DEFAULT_OUTPUT)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote agent eval report to {output}")


if __name__ == "__main__":
    main()
