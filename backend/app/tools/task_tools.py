"""Task tool stub (Sprint 5 will implement real task status)."""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.tools.base import BaseTool, ToolError


class GetTaskStatusArgs(BaseModel):
    task_id: str = Field(..., description="异步任务 id")


class GetTaskStatusTool(BaseTool):
    name = "get_task_status"
    description = "查询异步任务状态（Sprint 5 接入 Redis Worker 后可用）"
    args_schema = GetTaskStatusArgs

    def run(self, task_id: str):
        raise ToolError("Task tracking is not available yet.", "TASK_NOT_FOUND")