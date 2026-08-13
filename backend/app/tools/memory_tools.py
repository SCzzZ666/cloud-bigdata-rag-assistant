"""Memory tools (Sprint 4 P0): learning history and note saving.

These tools persist into the ``memory_items`` table so long-term memory can be
viewed/modified/deleted through the memory CRUD API.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.repositories import MemoryItemRepository, new_id
from app.services.log_service import list_logs
from app.tools.base import BaseTool


class GetLearningHistoryArgs(BaseModel):
    user_id: str = Field(..., description="用户 id")
    limit: int = Field(default=10, ge=1, le=100)


class GetLearningHistoryTool(BaseTool):
    name = "get_learning_history"
    description = "获取用户的学习历史（笔记 + 最近问答）"
    args_schema = GetLearningHistoryArgs

    def run(self, user_id: str, limit: int) -> dict[str, Any]:
        notes = MemoryItemRepository().list_by_user(user_id, item_type="note", limit=limit)
        recent_questions = [
            {
                "question": log.question,
                "source_count": log.source_count,
                "created_at": log.created_at,
            }
            for log in list_logs()[:limit]
        ]
        return {
            "user_id": user_id,
            "notes": [
                {"id": note.id, "content": note.content, "created_at": str(note.created_at)}
                for note in notes
            ],
            "recent_questions": recent_questions,
        }


class SaveLearningNoteArgs(BaseModel):
    user_id: str = Field(..., description="用户 id")
    content: str = Field(..., description="学习笔记内容")
    sources: list[str] = Field(default_factory=list, description="相关来源文件名")


class SaveLearningNoteTool(BaseTool):
    name = "save_learning_note"
    description = "保存一条学习笔记到长期记忆"
    args_schema = SaveLearningNoteArgs

    def run(self, user_id: str, content: str, sources: list[str]) -> dict[str, Any]:
        note = MemoryItemRepository().create(
            {
                "id": new_id("mem"),
                "user_id": user_id,
                "item_type": "note",
                "content": content,
                "metadata": {"sources": sources},
            }
        )
        return {"memory_item_id": note.id, "saved": True}