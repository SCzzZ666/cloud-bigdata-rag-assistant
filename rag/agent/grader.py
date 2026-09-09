"""Graders for the EduRAG agent (Sprint 3).

- RetrievalGrader: judge whether recalled chunks are relevant enough.
- QueryRewriter:  produce a rewritten query when recall quality is low.
- CitationVerifier: verify every source can be traced back to a real chunk.
- AnswerGrader: confidence estimate for the generated answer.

Deterministic baseline so the agent behaves predictably in tests and in mock-LLM
mode; the same functions are reused by the Function-Calling node wrappers later.
"""

from __future__ import annotations

import re
from typing import Any

from rag.text_splitter import tokenize_for_bm25

RELEVANCE_SCORE_THRESHOLD = 0.35
MIN_LEXICAL_OVERLAP = 0.10


def _content_overlap(question: str, content: str) -> float:
    query_tokens = set(tokenize_for_bm25(question))
    content_tokens = set(tokenize_for_bm25(content))
    if not query_tokens or not content_tokens:
        return 0.0
    return len(query_tokens & content_tokens) / len(query_tokens)


def grade_retrieval(question: str, results: list[dict[str, Any]]) -> str:
    """Return 'relevant' | 'irrelevant' | 'empty'.

    A chunk is relevant only when BOTH the semantic score is above the
    threshold AND the lexical overlap with the question is non-trivial. The
    AND condition prevents false positives from generic character bigrams
    (e.g. 天气/公园 content matching a MapReduce question).
    """
    if not results:
        return "empty"

    for result in results[:5]:
        score = float(result.get("score") or 0)
        content = str(result.get("content") or "")
        overlap = _content_overlap(question, content)
        if score >= RELEVANCE_SCORE_THRESHOLD and overlap >= MIN_LEXICAL_OVERLAP:
            return "relevant"
    return "irrelevant"


REWRITE_SYSTEM_PROMPT = (
    "你是检索查询改写助手。请把用户问题改写成一个更适合在课程知识库中做关键词检索的查询，"
    "保留核心概念、专有名词与技术术语，去掉口语化与寒暄。只输出改写后的查询文本，不要解释。"
)


def rewrite_query(question: str, attempts: int) -> str:
    """Deterministic fallback rewrite: collapse whitespace, keep the question intact."""
    return " ".join((question or "").split())


def rewrite_query_with_llm(question: str, client: Any) -> str:
    """Rewrite the query via an LLM when a real client is available; else degrade."""
    if client is None or getattr(client, "mode", "mock") != "real":
        return rewrite_query(question, 1)
    try:
        rewritten = client.chat(
            messages=[
                {"role": "system", "content": REWRITE_SYSTEM_PROMPT},
                {"role": "user", "content": (question or "").strip()},
            ],
            temperature=0.2,
            max_tokens=256,
        )
        rewritten = str(rewritten or "").strip()
        return rewritten or rewrite_query(question, 1)
    except Exception:
        return rewrite_query(question, 1)


def answer_grade(answer: str, sources: list[dict[str, Any]]) -> dict[str, Any]:
    """Deterministic answer quality estimation: completeness / faithfulness."""
    has_content = bool(str(answer or "").strip())
    faithful = len(sources) > 0 or "无法" in str(answer) or "不足" in str(answer)
    confidence = 0.0
    if has_content:
        confidence += 0.4
        if faithful:
            confidence += 0.4
        if len(sources) >= 1:
            confidence += 0.2
    return {
        "completeness": float(has_content),
        "faithfulness": float(faithful),
        "confidence": round(confidence, 2),
    }


_CITATION_PATTERN = re.compile(r"(?:\[src\]|\[来源|\[资料)(\d+)|\bchunk_[\w-]{6,}\b")


def verify_citations(answer: str, sources: list[dict[str, Any]], available_chunk_ids: set[str]) -> bool:
    """Return True when every cited source id exists in the current index."""
    if not sources:
        return True
    for source in sources:
        chunk_id = str(source.get("chunk_id") or "")
        if chunk_id and chunk_id not in available_chunk_ids:
            return False
        if source.get("filename") is None or source.get("chunk_index") is None:
            return False
    return True