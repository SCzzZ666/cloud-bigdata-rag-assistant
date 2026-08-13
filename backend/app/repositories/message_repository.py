from __future__ import annotations

from sqlalchemy import select

from app.models import MessageModel
from app.repositories.base import BaseRepository


class MessageRepository(BaseRepository[MessageModel]):
    """Short-term memory storage: recent messages per session."""

    model = MessageModel

    def list_by_session(self, session_id: str, *, limit: int = 20) -> list[MessageModel]:
        bounded_limit = max(1, min(int(limit), 100))
        with self.session_factory() as db:
            stmt = (
                select(MessageModel)
                .where(MessageModel.session_id == session_id)
                .order_by(MessageModel.created_at.desc())
                .limit(bounded_limit)
            )
            return list(reversed(db.scalars(stmt).all()))

    def count_by_session(self, session_id: str) -> int:
        with self.session_factory() as db:
            return len(db.scalars(select(MessageModel.id).where(MessageModel.session_id == session_id)).all())

    def delete_by_session(self, session_id: str) -> int:
        with self.session_factory() as db:
            records = db.scalars(select(MessageModel).where(MessageModel.session_id == session_id)).all()
            for record in records:
                db.delete(record)
            db.commit()
            return len(records)