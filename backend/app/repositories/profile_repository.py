from __future__ import annotations

from typing import Any, Optional

from sqlalchemy import select

from app.models import MemoryItemModel, SessionSummaryModel, UserProfileModel
from app.repositories.base import BaseRepository


class UserProfileRepository(BaseRepository[UserProfileModel]):
    model = UserProfileModel

    def get_by_user(self, user_id: str) -> UserProfileModel | None:
        with self.session_factory() as db:
            return db.scalar(select(UserProfileModel).where(UserProfileModel.user_id == user_id))


class MemoryItemRepository(BaseRepository[MemoryItemModel]):
    model = MemoryItemModel

    def list_by_user(
        self,
        user_id: str,
        *,
        item_type: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[MemoryItemModel]:
        bounded_limit = max(1, min(int(limit), 500))
        stmt = select(MemoryItemModel).where(MemoryItemModel.user_id == user_id)
        if item_type:
            stmt = stmt.where(MemoryItemModel.item_type == item_type)
        stmt = stmt.order_by(MemoryItemModel.created_at.desc()).limit(bounded_limit).offset(max(0, int(offset)))
        with self.session_factory() as db:
            return list(db.scalars(stmt).all())


class SessionSummaryRepository(BaseRepository[SessionSummaryModel]):
    model = SessionSummaryModel

    def list_by_session(self, session_id: str, *, limit: int = 10) -> list[SessionSummaryModel]:
        bounded_limit = max(1, min(int(limit), 100))
        with self.session_factory() as db:
            stmt = (
                select(SessionSummaryModel)
                .where(SessionSummaryModel.session_id == session_id)
                .order_by(SessionSummaryModel.created_at.desc())
                .limit(bounded_limit)
            )
            return list(db.scalars(stmt).all())