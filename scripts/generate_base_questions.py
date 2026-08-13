"""Deterministically generate 100 base questions from course test materials.

Each question is tagged with the exact source chunk(s) (relevant_chunk_ids)
so Sprint 2 metrics (Recall@K / MRR / citation) can be computed without any
judgement calls.

Run from the repository root:

    python scripts/generate_base_questions.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from rag.document_loader import load_document  # noqa: E402
from rag.text_splitter import split_text, tokenize_for_bm25  # noqa: E402

TEST_FILES = [
    PROJECT_ROOT / "data" / "raw" / "cloud_course_test_files" / "cloud_course_notes.txt",
    PROJECT_ROOT / "data" / "raw" / "cloud_course_test_files" / "cloud_course_handbook.docx",
]

TARGET_COUNT = 100

_TEMPLATES = [
    "请问，{topic} 主要讲了什么内容？",
    "根据课程资料，{topic} 是什么？",
    "请用自己的话解释 {topic}。",
    "关于 {topic}，课程资料给出了怎样的说明？",
    "{topic} 的核心要点有哪些？",
    "课程中提到，{topic} 具有哪些特点？",
    "请结合资料介绍 {topic}。",
    "资料里如何定义 {topic}？",
    "请说明 {topic} 在云计算课程中的地位。",
    "关于 {topic}，你了解多少？",
]
# Additional templates to reduce repetition for overlapping topics.
_EXTRA_TEMPLATES = [
    "{topic} 的作用是什么？",
    "为什么需要 {topic}？",
    "{topic} 有哪些常见分类？",
    "举例说明 {topic} 在实际中的应用。",
    "{topic} 与其他技术相比有什么优势？",
    "请列出与 {topic} 相关的课程要点。",
    "{topic} 的主要组件包括什么？",
    "资料中关于 {topic} 的结论是什么？",
]


def _pick_topic(chunk: dict[str, Any], template_index: int) -> str:
    """Pick a topic string from the chunk for question templates."""
    content = str(chunk.get("content") or "")
    tokens = tokenize_for_bm25(content)
    meaningful = [
        token
        for token in tokens
        if len(token) >= 2 and token not in {"请问", "主要", "根据", "课程", "资料", "里面", "说明", "介绍", "了解", "内容", "要点"}
    ]
    if not meaningful:
        return content[:24]
    # Deterministic pick that varies with template index.
    selected = meaningful[(template_index * 7 + 3) % len(meaningful)]
    upper = selected.upper()
    if any(ch.isupper() for ch in selected) or upper in {"RAG", "FAISS", "API", "SQL", "SDN", "NFV", "K8S", "OSS", "IaaS", "PaaS", "SaaS"}:
        return upper
    return selected


def generate_questions(chunks: list[dict[str, Any]], count: int = TARGET_COUNT) -> list[dict[str, Any]]:
    """Cycle chunks and templates deterministically to build exactly ``count`` questions."""

    all_templates = _TEMPLATES + _EXTRA_TEMPLATES
    questions: list[dict[str, Any]] = []
    dedupe: set[str] = set()
    index = 0
    while len(questions) < count:
        chunk = chunks[index % len(chunks)]
        template_index = index % len(all_templates)
        template = all_templates[template_index]
        topic = _pick_topic(chunk, template_index)
        question_text = template.format(topic=topic)

        key = (topic.lower(), template_index % 3)
        if question_text not in dedupe:
            dedupe.add(question_text)
            questions.append(
                {
                    "question_id": f"q{len(questions) + 1:03d}",
                    "question": question_text,
                    "document_id": chunk["document_id"],
                    "relevant_chunk_ids": [chunk["chunk_id"]],
                }
            )
        index += 1
        if index > len(chunks) * len(all_templates) * 4:
            # Degenerate guard: never expect this with real course material.
            remaining = count - len(questions)
            for offset in range(remaining):
                question_text = f"根据课程资料，请说明资料中第 {offset + 1} 个要点。"
                questions.append(
                    {
                        "question_id": f"q{len(questions) + 1:03d}",
                        "question": question_text,
                        "document_id": chunk["document_id"],
                        "relevant_chunk_ids": [chunk["chunk_id"]],
                    }
                )
            break
    return questions


def main() -> None:
    documents: list[dict[str, Any]] = []
    all_chunks: list[dict[str, Any]] = []
    for file_path in TEST_FILES:
        if not file_path.exists():
            print(f"skip missing: {file_path}")
            continue
        try:
            document, raw_text, segments = load_document(file_path)
            chunks = split_text(document=document, raw_text=raw_text, segments=segments)
        except Exception as exc:  # e.g. textless PDF
            print(f"skip unparseable: {file_path.name} ({exc.__class__.__name__})")
            continue
        documents.append({"document_id": document["document_id"], "filename": document["filename"]})
        all_chunks.extend(chunks)

    if not all_chunks:
        print("No parseable chunks; cannot generate base questions.")
        return

    questions = generate_questions(all_chunks, TARGET_COUNT)
    payload = {
        "count": len(questions),
        "documents": documents,
        "chunks": all_chunks,
        "questions": questions,
    }
    output_path = PROJECT_ROOT / "docs" / "evaluation" / "base_questions_100.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"generated {len(questions)} base questions -> {output_path}")


if __name__ == "__main__":
    main()