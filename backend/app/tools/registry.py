"""Tool registry bootstrap: registers every P0/P1 tool."""

from __future__ import annotations

from app.tools.base import ToolRegistry
from app.tools.knowledge_tools import (
    GetChunkContentTool,
    GetDocumentDetailTool,
    GetDocumentListTool,
    GetKnowledgeBaseStatsTool,
    GetQaLogsTool,
    SearchCourseKnowledgeTool,
)
from app.tools.llm_tools import CompareCourseConceptsTool, SummarizeDocumentTool
from app.tools.memory_tools import GetLearningHistoryTool, SaveLearningNoteTool
from app.tools.task_tools import GetTaskStatusTool

_registry: ToolRegistry | None = None


def build_registry() -> ToolRegistry:
    registry = ToolRegistry()
    for tool in (
        SearchCourseKnowledgeTool(),
        GetDocumentListTool(),
        GetDocumentDetailTool(),
        GetChunkContentTool(),
        SummarizeDocumentTool(),
        CompareCourseConceptsTool(),
        GetLearningHistoryTool(),
        SaveLearningNoteTool(),
        GetQaLogsTool(),
        GetKnowledgeBaseStatsTool(),
        GetTaskStatusTool(),
    ):
        registry.register(tool)
    return registry


def get_registry() -> ToolRegistry:
    global _registry
    if _registry is None:
        _registry = build_registry()
    return _registry