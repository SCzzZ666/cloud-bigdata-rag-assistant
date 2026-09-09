"""Task status tool (Sprint 5): reads the async document-processing table."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.repositories.task_repository import TaskRepository, task_to_dict
from app.tools.base import BaseTool, ToolError


class GetTaskStatusArgs(BaseModel):
    task_id: str = Field(..., description="异步任务 id")


class GetTaskStatusTool(BaseTool):
    name = "get_task_status"
    description = "查询异步文档处理任务的状态与进度"
    args_schema = GetTaskStatusArgs

    def run(self, task_id: str) -> dict[str, Any]:
        task = TaskRepository().get_task(task_id)
        if task is None:
            raise ToolError("Task not found.", "TASK_NOT_FOUND")
        return task_to_dict(task)
