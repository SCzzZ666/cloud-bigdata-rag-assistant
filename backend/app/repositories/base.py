from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Generic, Sequence, TypeVar

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.database import SessionLocal

ModelT = TypeVar("ModelT")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def new_id(prefix: str) -> str:
    """Generate a compact unique id like ``usr_1a2b3c4d5e6f``."""
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


class BaseRepository(Generic[ModelT]):
    """Generic CRUD repository.

    Each public method opens a short-lived session from the injected session
    factory. Tests can substitute their own factory; production uses the
    project-wide ``SessionLocal``.
    """

    model: type[ModelT]

    def __init__(self, session_factory: sessionmaker | None = None) -> None:
        self.session_factory = session_factory or SessionLocal

    def get(self, record_id: str) -> ModelT | None:
        with self.session_factory() as db:
            return db.get(self.model, record_id)

    def list(self, *, limit: int = 100, offset: int = 0) -> list[ModelT]:
        bounded_limit = max(1, min(int(limit), 500))
        bounded_offset = max(0, int(offset))
        with self.session_factory() as db:
            stmt = select(self.model).order_by(self.model.created_at.desc()).limit(bounded_limit).offset(bounded_offset)
            return list(db.scalars(stmt).all())

    def count(self) -> int:
        with self.session_factory() as db:
            return int(db.scalar(select(func.count()).select_from(self.model)) or 0)

    def create(self, values: dict[str, Any]) -> ModelT:
        with self.session_factory() as db:
            record = self.model(**values)
            db.add(record)
            db.commit()
            db.refresh(record)
            return record

    def update(self, record_id: str, values: dict[str, Any]) -> ModelT | None:
        with self.session_factory() as db:
            record = db.get(self.model, record_id)
            if record is None:
                return None
            for field, value in values.items():
                if hasattr(record, field):
                    setattr(record, field, value)
            db.commit()
            db.refresh(record)
            return record

    def delete(self, record_id: str) -> bool:
        with self.session_factory() as db:
            record = db.get(self.model, record_id)
            if record is None:
                return False
            db.delete(record)
            db.commit()
            return True

    def exists(self, record_id: str) -> bool:
        with self.session_factory() as db:
            return db.get(self.model, record_id) is not None

    def _scalar(self, stmt: Any) -> Any:
        with self.session_factory() as db:
            return db.scalar(stmt)