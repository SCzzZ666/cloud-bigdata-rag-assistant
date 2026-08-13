from typing import Any, Optional

from pydantic import BaseModel, Field


class MemoryItemCreateRequest(BaseModel):
    user_id: str
    content: str = Field(min_length=1)
    item_type: str = Field(default="note", max_length=32)
    sources: list[str] = Field(default_factory=list)


class MemoryItemUpdateRequest(BaseModel):
    content: str = Field(min_length=1)


class MemoryItemOut(BaseModel):
    id: str
    user_id: str
    item_type: str
    content: Optional[str] = None
    metadata: dict[str, Any]
    created_at: str
    updated_at: str


class MemoryListOut(BaseModel):
    items: list[MemoryItemOut]
    total: int


class MemoryProfileUpdateRequest(BaseModel):
    preferences: dict[str, Any] = Field(default_factory=dict)
    memory_enabled: Optional[bool] = None


class MemoryProfileOut(BaseModel):
    user_id: str
    preferences: dict[str, Any]
    memory_enabled: bool


class SessionSummaryOut(BaseModel):
    session_id: str
    summary: Optional[str] = None