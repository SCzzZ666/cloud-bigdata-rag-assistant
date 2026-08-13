"""LLM-driven tools (Sprint 4 P0): document summary and concept comparison.

In mock-LLM environments these tools degrade deterministically instead of
failing: they return previews of the relevant chunks.
"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from app.database import SessionLocal
from app.models import ChunkModel
from app.tools.base import BaseTool, ToolError
from rag.hybrid_store import load_or_build_bm25
from rag.llm_client import LLMProviderUnavailableError, get_llm_client
from rag.retriever import Retriever
from app.core.settings import settings
from rag.embedding import EmbeddingProvider


def _load_chunks_for_document(document_id: str) -> list[dict[str, Any]]:
    with SessionLocal() as db:
        chunks = (
            db.query(ChunkModel)
            .filter(ChunkModel.document_id == document_id)
            .order_by(ChunkModel.chunk_index)
            .all()
        )
    if not chunks:
        raise ToolError("Document has no chunks; rebuild its index first.", "CHUNK_NOT_FOUND")
    return [
        {
            "chunk_id": chunk.chunk_id,
            "document_id": chunk.document_id,
            "filename": chunk.filename,
            "page": chunk.page,
            "chunk_index": chunk.chunk_index,
            "content": chunk.content,
            "source": {"filename": chunk.filename, "page": chunk.page, "chunk_index": chunk.chunk_index},
        }
        for chunk in chunks
    ]


def _safe_llm(summarized_result: str, mock_fallback: str) -> str:
    try:
        client = get_llm_client(provider=settings.llm_provider)
        return client.chat(
            messages=[
                {"role": "system", "content": "你是课程资料整理助手，请用简洁的中文总结给定资料。"},
                {"role": "user", "content": summarized_result},
            ],
            temperature=0.2,
            max_tokens=1024,
        )
    except LLMProviderUnavailableError:
        return mock_fallback


class SummarizeDocumentArgs(BaseModel):
    document_id: str = Field(..., description="文档 id")
    max_length: int = Field(default=300, ge=50, le=2000, description="摘要目标长度")


class SummarizeDocumentTool(BaseTool):
    name = "summarize_document"
    description = "总结单个课程文档的核心内容"
    args_schema = SummarizeDocumentArgs
    timeout_seconds = 60.0

    def run(self, document_id: str, max_length: int) -> dict[str, Any]:
        chunks = _load_chunks_for_document(document_id)
        joined = "\n\n".join(
            f"[{item['chunk_index']}] {item['content']}" for item in chunks[:12]
        )
        summary = _safe_llm(joined, joined[:max_length])
        return {"document_id": document_id, "summary": summary, "chunk_count": len(chunks)}


class CompareCourseConceptsArgs(BaseModel):
    concepts: list[str] = Field(..., min_length=2, max_length=5, description="要对比的概念（至少 2 个）")
    document_ids: list[str] = Field(default_factory=list, description="限定文档")


class CompareCourseConceptsTool(BaseTool):
    name = "compare_course_concepts"
    description = "对比多个课程概念，返回每个概念的资料证据与差异说明"
    args_schema = CompareCourseConceptsArgs
    timeout_seconds = 60.0

    def run(self, concepts: list[str], document_ids: list[str]) -> dict[str, Any]:
        retriever = Retriever(
            index_dir=settings.vector_store_dir,
            embedding_provider=EmbeddingProvider(
                model_name=settings.rag_embedding_model_path,
                mode=settings.rag_embedding_mode,
            ),
        )
        evidence: dict[str, list[dict[str, Any]]] = {}
        for concept in concepts:
            try:
                retriever.load()
            except FileNotFoundError:
                continue
            if not retriever.bm25:
                try:
                    retriever.set_bm25(load_or_build_bm25(settings.vector_store_dir))
                except FileNotFoundError:
                    retriever.bm25 = None
            results = retriever.retrieve(concept, top_k=3)
            evidence[concept] = [
                {
                    "filename": item["source"]["filename"],
                    "chunk_index": item["source"]["chunk_index"],
                    "score": round(float(item["score"]), 4),
                    "content": str(item["content"])[:200],
                }
                for item in results
            ]

        comparison = _safe_llm(
            "\n\n".join(f"概念「{name}」：{items}" for name, items in evidence.items() if items),
            "\n".join(f"{name}：{len(items)} 条资料证据" for name, items in evidence.items()),
        )
        return {"comparison": comparison, "evidence": evidence}