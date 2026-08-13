"""Knowledge/document/statistic tools (Sprint 4 P0).

Reuses the backend services and the hybrid retriever; no duplicated retrieval
logic.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.core.settings import settings
from app.database import SessionLocal
from app.models import ChunkModel, DocumentModel
from app.repositories import DocumentRepository
from app.services.log_service import list_logs
from app.services.stats_service import get_stats
from app.tools.base import BaseTool, ToolError
from rag.embedding import EmbeddingProvider
from rag.hybrid_store import load_or_build_bm25
from rag.retriever import Retriever

DEFAULT_TOP_K = 5
_DOCUMENT_REPO = DocumentRepository()


class _HybridRetrieverCache:
    _retriever: Optional[Retriever] = None

    @classmethod
    def get(cls) -> Retriever:
        if cls._retriever is None:
            cls._retriever = Retriever(
                index_dir=settings.vector_store_dir,
                embedding_provider=EmbeddingProvider(
                    model_name=settings.rag_embedding_model_path,
                    mode=settings.rag_embedding_mode,
                ),
            )
            cls._retriever.load()
            cls._retriever.set_bm25(load_or_build_bm25(settings.vector_store_dir))
        return cls._retriever


class SearchCourseKnowledgeArgs(BaseModel):
    query: str = Field(..., description="查询问题")
    top_k: int = Field(default=DEFAULT_TOP_K, ge=1, le=10, description="返回数量")
    document_ids: list[str] = Field(default_factory=list, description="限定文档 id 列表（空则不限）")
    score_threshold: float = Field(default=0.0, ge=0.0, le=1.0, description="最低相似度阈值")


class SearchCourseKnowledgeTool(BaseTool):
    name = "search_course_knowledge"
    description = "在课程知识库中做混合检索（向量 + 关键词），返回相关课程资料片段"
    args_schema = SearchCourseKnowledgeArgs
    timeout_seconds = 30.0

    def run(self, query: str, top_k: int, document_ids: list[str], score_threshold: float) -> dict[str, Any]:
        try:
            results = _HybridRetrieverCache.get().retrieve(query, top_k=max(top_k * 2, 10))
        except FileNotFoundError:
            return {"items": [], "total": 0}

        filtered = []
        for item in results:
            if float(item.get("score") or 0) < score_threshold:
                continue
            if document_ids and item.get("document_id") not in document_ids:
                continue
            filtered.append(item)
        return {"items": filtered[:top_k], "total": len(filtered)}


class GetDocumentListArgs(BaseModel):
    course_id: str = Field(default="", description="课程标识（当前文档无课程维度，保留契约字段）")
    limit: int = Field(default=50, ge=1, le=500)


class GetDocumentListTool(BaseTool):
    name = "get_document_list"
    description = "获取知识库中的文档列表"
    args_schema = GetDocumentListArgs

    def run(self, course_id: str, limit: int) -> dict[str, Any]:
        documents = [
            {
                "document_id": document.document_id,
                "filename": document.filename,
                "file_type": document.file_type,
                "file_size": document.file_size,
                "status": document.status,
                "chunk_count": document.chunk_count,
                "created_at": document.created_at,
            }
            for document in _DOCUMENT_REPO.list(limit=limit)
        ]
        return {"items": documents, "total": len(documents)}


class GetDocumentDetailArgs(BaseModel):
    document_id: str = Field(..., description="文档 id")


class GetDocumentDetailTool(BaseTool):
    name = "get_document_detail"
    description = "获取单个文档的详情与切片统计"
    args_schema = GetDocumentDetailArgs

    def run(self, document_id: str) -> dict[str, Any]:
        document = _DOCUMENT_REPO.get(document_id)
        if document is None:
            raise ToolError("Document not found.", "DOCUMENT_NOT_FOUND")
        processed_path = Path(settings.processed_dir) / f"{document_id}.json"
        with SessionLocal() as db:
            chunk_count = len(
                db.query(ChunkModel).filter(ChunkModel.document_id == document_id).all()
            )
        return {
            "document_id": document.document_id,
            "filename": document.filename,
            "file_type": document.file_type,
            "status": document.status,
            "chunk_count": chunk_count,
            "has_processed_json": processed_path.exists(),
            "created_at": document.created_at,
        }


class GetChunkContentArgs(BaseModel):
    chunk_id: str = Field(..., description="切片 id")


class GetChunkContentTool(BaseTool):
    name = "get_chunk_content"
    description = "按 chunk_id 获取切片原始内容"
    args_schema = GetChunkContentArgs
    max_result_chars = 4000

    def run(self, chunk_id: str) -> dict[str, Any]:
        with SessionLocal() as db:
            chunk = db.get(ChunkModel, chunk_id)
            if chunk is None:
                raise ToolError("Chunk not found.", "CHUNK_NOT_FOUND")
            return {
                "chunk_id": chunk.chunk_id,
                "document_id": chunk.document_id,
                "filename": chunk.filename,
                "page": chunk.page,
                "chunk_index": chunk.chunk_index,
                "content": chunk.content,
            }


class GetKnowledgeBaseStatsArgs(BaseModel):
    course_id: str = Field(default="", description="课程标识（当前为全局知识库统计）")


class GetKnowledgeBaseStatsTool(BaseTool):
    name = "get_knowledge_base_stats"
    description = "获取知识库统计（文档数、切片数、问答数）"
    args_schema = GetKnowledgeBaseStatsArgs

    def run(self, course_id: str) -> dict[str, Any]:
        stats = get_stats()
        return stats.model_dump()


class GetQaLogsArgs(BaseModel):
    session_id: str = Field(default="", description="会话 id（空则返回最近日志）")
    limit: int = Field(default=10, ge=1, le=100)


class GetQaLogsTool(BaseTool):
    name = "get_qa_logs"
    description = "获取问答日志（用于 Agent 回顾历史问答）"
    args_schema = GetQaLogsArgs

    def run(self, session_id: str, limit: int) -> dict[str, Any]:
        logs = list_logs()
        items = [
            {
                "log_id": log.log_id,
                "question": log.question,
                "answer": log.answer[:500],
                "source_count": log.source_count,
                "model": log.model,
                "created_at": log.created_at,
            }
            for log in logs[:limit]
        ]
        return {"session_id": session_id, "items": items, "total": len(items)}