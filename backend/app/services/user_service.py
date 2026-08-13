from __future__ import annotations

from typing import Optional

from sqlalchemy.exc import IntegrityError

from app.api.schemas.users import (
    SessionCreateRequest,
    SessionListOut,
    SessionOut,
    SessionUpdateRequest,
    UserCreateRequest,
    UserListOut,
    UserOut,
    UserUpdateRequest,
)
from app.core.exceptions import AlreadyExistsError, NotFoundError
from app.models import SessionModel, UserModel
from app.repositories import new_id
from app.repositories.session_repository import SessionRepository
from app.repositories.user_repository import UserRepository


def _to_user_schema(user: UserModel) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        role=user.role,
        email=user.email,
        avatar_url=user.avatar_url,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


def _to_session_schema(session: SessionModel) -> SessionOut:
    return SessionOut(
        id=session.id,
        user_id=session.user_id,
        title=session.title,
        state=session.state,
        created_at=session.created_at,
        updated_at=session.updated_at,
    )


class UserService:
    def __init__(
        self,
        user_repo: Optional[UserRepository] = None,
        session_repo: Optional[SessionRepository] = None,
    ) -> None:
        self.user_repo = user_repo or UserRepository()
        self.session_repo = session_repo or SessionRepository()

    def create_user(self, request: UserCreateRequest) -> UserOut:
        if self.user_repo.username_exists(request.username):
            raise AlreadyExistsError(
                f"Username '{request.username}' already exists.",
                error_code="USERNAME_ALREADY_EXISTS",
            )
        values = {
            "id": new_id("usr"),
            "username": request.username,
            "display_name": request.display_name,
            "role": request.role,
            "email": request.email,
        }
        try:
            user = self.user_repo.create(values)
        except IntegrityError as exc:
            raise AlreadyExistsError(
                f"Username '{request.username}' already exists.",
                error_code="USERNAME_ALREADY_EXISTS",
            ) from exc
        return _to_user_schema(user)

    def get_user(self, user_id: str) -> UserOut:
        user = self.user_repo.get(user_id)
        if user is None:
            raise NotFoundError("User not found.", error_code="USER_NOT_FOUND")
        return _to_user_schema(user)

    def list_users(self, *, limit: int = 100, offset: int = 0) -> UserListOut:
        users = self.user_repo.list(limit=limit, offset=offset)
        total = self.user_repo.count()
        return UserListOut(
            items=[_to_user_schema(user) for user in users],
            total=total,
            limit=max(1, min(int(limit), 500)),
            offset=max(0, int(offset)),
        )

    def update_user(self, user_id: str, request: UserUpdateRequest) -> UserOut:
        if not self.user_repo.exists(user_id):
            raise NotFoundError("User not found.", error_code="USER_NOT_FOUND")
        values = {key: value for key, value in request.model_dump(exclude_unset=True).items() if value is not None}
        user = self.user_repo.update(user_id, values)
        assert user is not None
        return _to_user_schema(user)

    def delete_user(self, user_id: str) -> None:
        if not self.user_repo.delete(user_id):
            raise NotFoundError("User not found.", error_code="USER_NOT_FOUND")


class SessionService:
    def __init__(self, session_repo: Optional[SessionRepository] = None) -> None:
        self.session_repo = session_repo or SessionRepository()

    def create_session(self, request: SessionCreateRequest) -> SessionOut:
        values = {
            "id": new_id("ses"),
            "user_id": request.user_id,
            "title": request.title or "新会话",
            "state": "active",
        }
        session = self.session_repo.create(values)
        return _to_session_schema(session)

    def get_session(self, session_id: str) -> SessionOut:
        session = self.session_repo.get(session_id)
        if session is None:
            raise NotFoundError("Session not found.", error_code="SESSION_NOT_FOUND")
        return _to_session_schema(session)

    def list_sessions(self, *, user_id: Optional[str] = None, limit: int = 100, offset: int = 0) -> SessionListOut:
        if user_id:
            sessions = self.session_repo.list_by_user(user_id, limit=limit, offset=offset)
            total = self.session_repo.count_by_user(user_id)
        else:
            sessions = self.session_repo.list(limit=limit, offset=offset)
            total = self.session_repo.count()
        return SessionListOut(
            items=[_to_session_schema(session) for session in sessions],
            total=total,
            limit=max(1, min(int(limit), 500)),
            offset=max(0, int(offset)),
        )

    def update_session(self, session_id: str, request: SessionUpdateRequest) -> SessionOut:
        values = {key: value for key, value in request.model_dump(exclude_unset=True).items() if value is not None}
        session = self.session_repo.update(session_id, values)
        if session is None:
            raise NotFoundError("Session not found.", error_code="SESSION_NOT_FOUND")
        return _to_session_schema(session)

    def delete_session(self, session_id: str) -> None:
        if not self.session_repo.delete(session_id):
            raise NotFoundError("Session not found.", error_code="SESSION_NOT_FOUND")