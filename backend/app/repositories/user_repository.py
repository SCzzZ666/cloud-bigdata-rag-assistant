from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.models import UserModel
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[UserModel]):
    model = UserModel

    def get_by_username(self, username: str) -> UserModel | None:
        with self.session_factory() as db:
            return db.scalar(select(UserModel).where(UserModel.username == username))

    def username_exists(self, username: str) -> bool:
        return self.get_by_username(username) is not None

    def find_by_ids(self, ids: list[str]) -> list[UserModel]:
        if not ids:
            return []
        with self.session_factory() as db:
            return list(db.scalars(select(UserModel).where(UserModel.id.in_(ids))).all())