from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class UserCreateRequest(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    display_name: str = Field(default="", max_length=128)
    role: Literal["student", "teacher", "admin"] = "student"
    email: Optional[str] = Field(default=None, max_length=128)

    @field_validator("username")
    @classmethod
    def _clean_username(cls, value: str) -> str:
        username = value.strip()
        if not username.isalnum() and not all(ch.isalnum() or ch in "_-" for ch in username):
            raise ValueError("username may only contain letters, digits, '_' and '-'")
        return username


class UserUpdateRequest(BaseModel):
    display_name: Optional[str] = Field(default=None, max_length=128)
    role: Optional[Literal["student", "teacher", "admin"]] = None
    email: Optional[str] = Field(default=None, max_length=128)
    avatar_url: Optional[str] = Field(default=None, max_length=512)


class UserOut(BaseModel):
    id: str
    username: str
    display_name: str
    role: str
    email: Optional[str] = None
    avatar_url: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class UserListOut(BaseModel):
    items: List[UserOut]
    total: int
    limit: int
    offset: int


class SessionCreateRequest(BaseModel):
    user_id: Optional[str] = None
    title: str = Field(default="新会话", max_length=255)


class SessionUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, max_length=255)
    state: Optional[Literal["active", "idle", "closed"]] = None


class SessionOut(BaseModel):
    id: str
    user_id: Optional[str] = None
    title: str
    state: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class SessionListOut(BaseModel):
    items: List[SessionOut]
    total: int
    limit: int
    offset: int