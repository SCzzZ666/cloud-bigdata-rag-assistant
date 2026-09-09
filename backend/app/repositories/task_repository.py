from __future__ import annotations

from typing import Any

from app.models import TaskModel
from app.repositories.base import BaseRepository


def task_to_dict(task: TaskModel) -> dict[str, Any]:
    """Serialize a task row into a JSON-safe dict (for API / tool responses)."""
    return {
        "task_id": task.task_id,
        "document_id": task.document_id,
        "task_type": task.task_type,
        "status": task.status,
        "current_step": task.current_step,
        "progress": float(task.progress or 0),
        "retry_count": int(task.retry_count or 0),
        "result": task.result,
        "error": task.error,
        "created_at": str(task.created_at) if task.created_at else None,
        "updated_at": str(task.updated_at) if task.updated_at else None,
    }


class TaskRepository(BaseRepository[TaskModel]):
    """Persistent task state for the async document-processing runner."""

    model = TaskModel

    def get_task(self, task_id: str) -> TaskModel | None:
        return self.get(task_id)
