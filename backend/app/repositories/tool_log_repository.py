from __future__ import annotations

from typing import Optional

from sqlalchemy import func, select

from app.models import ToolCallLogModel
from app.repositories.base import BaseRepository, new_id, utc_now_iso


class ToolCallLogRepository(BaseRepository[ToolCallLogModel]):
    """Persistent tool call log for observability / replay / failure analysis."""

    model = ToolCallLogModel

    def create_log(
        self,
        *,
        tool_name: str,
        arguments: dict,
        result_summary: str,
        status: str,
        error_code: Optional[str] = None,
        latency_ms: int = 0,
        session_id: Optional[str] = None,
        user_id: Optional[str] = None,
        agent_id: str = "edurag",
    ) -> ToolCallLogModel:
        import json

        return self.create(
            {
                "id": new_id("tcl"),
                "session_id": session_id,
                "user_id": user_id,
                "agent_id": agent_id,
                "tool_name": tool_name,
                "arguments_json": json.dumps(arguments or {}, ensure_ascii=False),
                "result_summary": result_summary[:2000],
                "status": status,
                "error_code": error_code,
                "latency_ms": int(latency_ms),
                "created_at": utc_now_iso(),
            }
        )

    def list_by_session(self, session_id: str, *, limit: int = 20) -> list[ToolCallLogModel]:
        bounded_limit = max(1, min(int(limit), 100))
        with self.session_factory() as db:
            stmt = (
                select(ToolCallLogModel)
                .where(ToolCallLogModel.session_id == session_id)
                .order_by(ToolCallLogModel.created_at.desc())
                .limit(bounded_limit)
            )
            return list(db.scalars(stmt).all())

    def count_by_tool(self) -> dict[str, int]:
        with self.session_factory() as db:
            rows = db.execute(
                select(ToolCallLogModel.tool_name, func.count()).group_by(ToolCallLogModel.tool_name)
            ).all()
            return {name: int(count) for name, count in rows}

    def failure_rate(self) -> float:
        with self.session_factory() as db:
            total = int(db.scalar(select(func.count()).select_from(ToolCallLogModel)) or 0)
            failed = int(
                db.scalar(
                    select(func.count()).select_from(ToolCallLogModel).where(ToolCallLogModel.status != "success")
                )
                or 0
            )
        return round(failed / total, 4) if total else 0.0