"""Intent routing + planner for the EduRAG agent (Sprint 3).

Rule-based first: an LLM is only asked to classify when the deterministic
heuristics are ambiguous, so tests stay deterministic and fast.
"""

from __future__ import annotations

import re
from typing import Any

_COMPARISON_PATTERN = re.compile(r"(与|和|x|vs|vs\.|对比|比较|difference|区别|分别|哪个更好|similar)")
_SUMMARY_PATTERN = re.compile(r"(总结|概述|概括|摘要|归纳|一句话|给我讲一下|what is .* summary|summar)")
_PLAN_PATTERN = re.compile(r"(规划|计划|步骤|流程|怎么学|如何学习|安排|schedule|plan|roadmap|路线图|学习计划)")
_MULTI_STEP_PATTERN = re.compile(r"(接下来|然后|同时|还有|并且|以及|再|同时还要)(怎么|如何|是什么|怎么做)")


def _has_multi_part(question: str) -> bool:
    parts = [part for part in re.split(r"[，,；;。？?！!。]", question) if part.strip()]
    return len(parts) >= 2


def detect_intent(question: str) -> tuple[str, str]:
    """Return (intent, reason).

    intents: knowledge_qa | comparison | summary | plan | off_topic
    """
    q = (question or "").strip().lower()
    if not q:
        return "off_topic", "empty_question"

    if _COMPARISON_PATTERN.search(q) or re.search(r"\b(vs\.?|versus)\b", q):
        return "comparison", "comparison_keywords"
    if _SUMMARY_PATTERN.search(q):
        return "summary", "summary_keywords"
    if _PLAN_PATTERN.search(q) or ("学习" in q and "计划" in q):
        return "plan", "plan_keywords"

    if not re.search(r"[\u4e00-\u9fff]", q) and not re.search(r"[a-z]", q):
        return "off_topic", "non_text_question"

    if _has_multi_part(question) or _MULTI_STEP_PATTERN.search(q):
        return "knowledge_qa", "multi_part_question"

    return "knowledge_qa", "default"


def build_plan(question: str, intent: str) -> list[dict[str, Any]]:
    """Build a simple execution plan for the Planner node.

    Simple questions: a single retrieval + answer step.
    Complex intent (comparison/summary/plan): multiple retrieval steps.
    """
    if intent in {"comparison", "summary", "plan"}:
        return [
            {"step": 1, "action": "retrieve", "description": "检索相关知识片段"},
            {"step": 2, "action": "retrieve_more", "description": "补充检索以覆盖多角度"},
            {"step": 3, "action": "answer", "description": "组织并生成最终答案"},
        ]
    return [
        {"step": 1, "action": "retrieve", "description": "检索相关课程资料"},
        {"step": 2, "action": "answer", "description": "生成带引用的答案"},
    ]


def should_use_retrieval_tool(intent: str) -> bool:
    return intent in {"knowledge_qa", "comparison", "summary", "plan"}