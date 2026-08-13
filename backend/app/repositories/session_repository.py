from __future__ import annotations

from sqlalchemy import select

from app.models import SessionModel
from app.repositories.base import BaseRepository


class SessionRepository(BaseRepository[SessionModel]):
    model = SessionModel

    def list_by_user(self, user_id: str, *, limit: int = 100, offset: int = 0) -> list[SessionModel]:
        bounded_limit = max(1, min(int(limit), 500))
        bounded_offset = max(0, int(offset))
        with self.session_factory() as db:
            stmt = (
                select(SessionModel)
                .where(SessionModel.user_id == user_id)
                .order_by(SessionModel.created_at.desc())
                .limit(bounded_limit)
                .offset(bounded_offset)
            )
            return list(db.scalars(stmt).all())

    def count_by_user(self, user_id: str) -> int:
        with self.session_factory() as db:
            return len(db.scalars(select(SessionModel.id).where(SessionModel.user_id == user_id)).all())