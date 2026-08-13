"""Tool registry infrastructure (Sprint 4 Function Calling).

Every Tool provides:
  - Pydantic argument schema
  - parameter descriptions
  - unified return envelope
  - permission check
  - timeout
  - error code
  - persistent call log
  - result size limit

The enriched envelope keeps the project's ``{success,data,message,error_code}``
shape and adds ``tool_name`` + ``latency_ms``.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from typing import Any, Optional, Type

from pydantic import BaseModel, ValidationError

from app.repositories import new_id
from app.repositories.tool_log_repository import ToolCallLogRepository


class ToolError(Exception):
    """Raised inside a tool implementation for a controlled failure."""

    def __init__(self, message: str, error_code: str = "TOOL_EXECUTION_FAILED") -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code


@dataclass
class ToolResult:
    success: bool
    data: Any
    message: str
    error_code: Optional[str]
    tool_name: str
    latency_ms: int = 0
    truncated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "success": self.success,
            "data": self.data,
            "message": self.message,
            "error_code": self.error_code,
            "tool_name": self.tool_name,
            "latency_ms": self.latency_ms,
            "truncated": self.truncated,
        }


_EXECUTOR = ThreadPoolExecutor(max_workers=8)


def _run_with_timeout(fn, timeout_seconds: float) -> Any:
    """Run a blocking tool call with a hard timeout on a worker thread."""
    future = _EXECUTOR.submit(fn)
    try:
        return future.result(timeout=timeout_seconds)
    except FutureTimeoutError:
        future.cancel()
        raise ToolError("Tool call timed out.", "TOOL_TIMEOUT")


class BaseTool:
    """Base class for all EduRAG tools.

    Subclasses define `name`, `description`, `args_schema` and implement `run`.
    """

    name: str = "base_tool"
    description: str = ""
    args_schema: Type[BaseModel] = BaseModel
    timeout_seconds: float = 15.0
    allowed_roles: tuple[str, ...] = ()  # empty tuple => any authenticated role
    max_result_chars: int = 3000

    def run(self, **kwargs: Any) -> Any:
        raise NotImplementedError

    def _check_permission(self, role: Optional[str]) -> None:
        if not self.allowed_roles:
            return
        if not role or role not in self.allowed_roles:
            raise ToolError("Permission denied for this tool.", "TOOL_PERMISSION_DENIED")

    def _limit_result(self, data: Any) -> tuple[Any, bool]:
        """Enforce the result size limit; returns (data, truncated)."""
        if isinstance(data, str):
            if len(data) <= self.max_result_chars:
                return data, False
            return data[: self.max_result_chars] + "...[truncated]", True
        try:
            encoded = json.dumps(data, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            return data, False
        if len(encoded) <= self.max_result_chars:
            return data, False
        truncated = encoded[: self.max_result_chars] + "...[truncated]"
        try:
            return json.loads(truncated), True
        except ValueError:
            return truncated, True

    def schema_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "parameters": self.args_schema.model_json_schema(),
            "timeout_seconds": self.timeout_seconds,
            "allowed_roles": list(self.allowed_roles),
        }

    def execute(
        self,
        *,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        agent_id: str = "edurag",
        **kwargs: Any,
    ) -> ToolResult:
        """Validate arguments, enforce permission/timeout, run, and log."""
        started = time.monotonic()
        tool_log_repo = ToolCallLogRepository()

        # 1. argument validation (Pydantic schema)
        try:
            validated = self.args_schema(**kwargs)
        except ValidationError:
            result = ToolResult(
                success=False,
                data=None,
                message="Tool arguments are invalid.",
                error_code="TOOL_ARGUMENT_INVALID",
                tool_name=self.name,
                latency_ms=0,
            )
            self._log_call(tool_log_repo, result, kwargs, started, session_id, user_id, agent_id)
            return result

        args = validated.model_dump(exclude={"role"} if hasattr(validated, "role") else set())
        role = getattr(validated, "role", None)

        # 2. permission check
        try:
            self._check_permission(role)
        except ToolError as exc:
            result = self._fail(exc, started)
            self._log_call(tool_log_repo, result, args, started, session_id, user_id, agent_id)
            return result

        # 3. run with timeout
        try:
            data = _run_with_timeout(lambda: self.run(**args), self.timeout_seconds)
        except ToolError as exc:
            result = self._fail(exc, started)
            self._log_call(tool_log_repo, result, args, started, session_id, user_id, agent_id)
            return result
        except Exception as exc:  # pragma: no cover - defensive guard
            result = self._fail(ToolError(f"Tool execution failed: {exc.__class__.__name__}"), started)
            self._log_call(tool_log_repo, result, args, started, session_id, user_id, agent_id)
            return result

        latency_ms = int((time.monotonic() - started) * 1000)
        data, truncated = self._limit_result(data)
        result = ToolResult(
            success=True,
            data=data,
            message="success",
            error_code=None,
            tool_name=self.name,
            latency_ms=latency_ms,
            truncated=truncated,
        )
        self._log_call(tool_log_repo, result, args, started, session_id, user_id, agent_id)
        return result

    def _log_call(
        self,
        repo: ToolCallLogRepository,
        result: ToolResult,
        arguments: dict[str, Any],
        started: float,
        session_id: Optional[str],
        user_id: Optional[str],
        agent_id: str,
    ) -> None:
        try:
            repo.create_log(
                tool_name=self.name,
                arguments=arguments,
                result_summary=json.dumps(result.to_dict(), ensure_ascii=False, default=str)[:500],
                status="success" if result.success else "error",
                error_code=result.error_code,
                latency_ms=result.latency_ms or int((time.monotonic() - started) * 1000),
                session_id=session_id,
                user_id=user_id,
                agent_id=agent_id,
            )
        except Exception:
            # Tool logging must never break tool execution.
            return

    def _fail(self, exc: ToolError, started: float) -> ToolResult:
        latency_ms = int((time.monotonic() - started) * 1000)
        return ToolResult(
            success=False,
            data=None,
            message=exc.message,
            error_code=exc.error_code,
            tool_name=self.name,
            latency_ms=latency_ms,
        )


class ToolRegistry:
    """Named tool collection with discovery for the agent ToolSelector."""

    def __init__(self) -> None:
        self._tools: dict[str, BaseTool] = {}

    def register(self, tool: BaseTool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"Tool already registered: {tool.name}")
        self._tools[tool.name] = tool

    def get(self, name: str) -> Optional[BaseTool]:
        return self._tools.get(name)

    def list_names(self) -> list[str]:
        return sorted(self._tools)

    def list_all(self) -> list[BaseTool]:
        return [self._tools[name] for name in self.list_names()]

    def schemas(self) -> list[dict[str, Any]]:
        return [tool.schema_json() for tool in self.list_all()]