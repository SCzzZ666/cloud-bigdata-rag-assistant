from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import BaseModel, utc_now


class TaskModel(BaseModel):
    """Async processing task (document parsing / indexing / rebuild).

    Tracks the PENDING → PARSING → CHUNKING → EMBEDDING → INDEXING → COMPLETED
    state machine so uploads can return immediately and the frontend can poll.
    """

    __tablename__ = "tasks"

    task_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    document_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    task_type: Mapped[str] = mapped_column(String(32), nullable=False, default="document_processing")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING", index=True)
    current_step: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    progress: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    result: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)
