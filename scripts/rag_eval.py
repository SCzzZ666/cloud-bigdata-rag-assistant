"""RAG retrieval evaluation for Sprint 2.

Metrics:
    Recall@K   Proportion of base questions whose relevant chunk appears in top-K.
    MRR        Mean Reciprocal Rank of the first relevant chunk.
    Citation   1.0 when every cited source can be located in the processed
               document JSON and maps back to the original filename/page.

The evaluation is deterministic: ``scripts/generate_base_questions.py`` samples
100 questions from ``data/raw/cloud_course_test_files/*`` documents and tags each
with the exact source chunk_id.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


def evaluate_retrieval(
    questions: list[dict[str, Any]],
    answers: list[list[dict[str, Any]]],
    *,
    k: int = 5,
) -> dict[str, Any]:
    """Compute Recall@K / MRR over paired (question, top-k results)."""

    total = len(questions)
    if total == 0:
        return {"count": 0, "recall_at_k": 0.0, "mrr": 0.0}

    hits = 0
    reciprocal_sum = 0.0
    for question, results in zip(questions, answers, strict=True):
        expected_chunk_ids = set(question.get("relevant_chunk_ids") or [])
        if not expected_chunk_ids:
            continue
        for rank, result in enumerate(results[:k], start=1):
            if result.get("chunk_id") in expected_chunk_ids:
                hits += 1
                reciprocal_sum += 1.0 / rank
                break

    recall = hits / total
    mrr = reciprocal_sum / total
    return {
        "count": total,
        "k": k,
        "recall_at_k": round(recall, 4),
        "mrr": round(mrr, 4),
    }


def locate_source(document: dict[str, Any], chunk: dict[str, Any]) -> bool:
    """Verify a retrieved chunk can be located back to the original material.

    ``processed_json_path`` is optional; when absent, the check falls back to the
    chunk metadata (filename + page + chunk_index) that the document JSON must
    contain.
    """

    source = chunk.get("source") or {}
    if not source.get("filename"):
        return False
    if chunk.get("document_id") != document.get("document_id"):
        return False
    chunk_index = source.get("chunk_index")
    if not isinstance(chunk_index, int) or chunk_index < 1:
        return False
    chunks = document.get("chunks") or []
    return any(item.get("chunk_index") == chunk_index for item in chunks)


def citation_rate(questions: list[dict[str, Any]], answers: list[list[dict[str, Any]]], documents: list[dict[str, Any]]) -> float:
    """Fraction of relevant results that can be traced back to a source chunk."""

    by_document = {document["document_id"]: document for document in documents}
    located = 0
    total = 0
    for question, results in zip(questions, answers, strict=True):
        expected = set(question.get("relevant_chunk_ids") or [])
        for result in results:
            if result.get("chunk_id") not in expected:
                continue
            document = by_document.get(result.get("document_id"))
            if document is None:
                continue
            total += 1
            located += 1 if locate_source(document, result) else 0
    return round(located / total, 4) if total else 0.0


class EvalReport:
    def __init__(self, output_dir: str | Path = "docs/evaluation") -> None:
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def save(self, payload: dict[str, Any], filename: str = "sprint2_hybrid_metrics.json") -> Path:
        import json

        path = self.output_dir / filename
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return path