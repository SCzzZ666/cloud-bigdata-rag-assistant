"""Memory service: CRUD over memory items / profiles / session summaries."""

from __future__ import annotations

from typing import Any, Optional

from app.core.exceptions import NotFoundError
from app.repositories import (
    MemoryItemRepository,
    SessionSummaryRepository,
    UserProfileRepository,
    new_id,
)
from app.repositories.base import utc_now_iso


class MemoryService:
    def __init__(self) -> None:
        self.memory_repo = MemoryItemRepository()
        self.profile_repo = UserProfileRepository()
        self.summary_repo = SessionSummaryRepository()

    def list_items(
        self,
        user_id: str,
        *,
        item_type: Optional[str] = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        items = self.memory_repo.list_by_user(user_id, item_type=item_type, limit=limit)
        return [
            {
                "id": item.id,
                "user_id": item.user_id,
                "item_type": item.item_type,
                "content": item.content,
                "metadata": item.metadata_ if hasattr(item, "metadata_") else item.metadata,
                "created_at": str(item.created_at),
                "updated_at": str(item.updated_at),
            }
            for item in items
        ]

    def create_item(self, user_id: str, content: str, item_type: str = "note", sources: list[str] | None = None) -> dict[str, Any]:
        item = self.memory_repo.create(
            {
                "id": new_id("mem"),
                "user_id": user_id,
                "item_type": item_type,
                "content": content,
                "metadata": {"sources": sources or []},
            }
        )
        return {"memory_item_id": item.id}

    def update_item(self, item_id: str, content: str) -> dict[str, Any]:
        item = self.memory_repo.update(item_id, {"content": content, "updated_at": utc_now_iso()})
        if item is None:
            raise NotFoundError("Memory item not found.", error_code="MEMORY_ITEM_NOT_FOUND")
        return {"memory_item_id": item.id, "updated": True}

    def delete_item(self, item_id: str) -> None:
        if not self.memory_repo.delete(item_id):
            raise NotFoundError("Memory item not found.", error_code="MEMORY_ITEM_NOT_FOUND")

    def get_profile(self, user_id: str) -> dict[str, Any]:
        profile = self.profile_repo.get_by_user(user_id)
        return {
            "user_id": user_id,
            "preferences": profile.preferences if profile else {},
            "memory_enabled": bool((profile.preferences if profile else {}).get("memory_enabled", True)),
        }

    def update_profile(self, user_id: str, preferences: dict[str, Any], memory_enabled: Optional[bool] = None) -> dict[str, Any]:
        profile = self.profile_repo.get_by_user(user_id)
        merged = dict(profile.preferences) if profile else {}
        merged.update(preferences or {})
        if memory_enabled is not None:
            merged["memory_enabled"] = bool(memory_enabled)
        if profile is None:
            self.profile_repo.create(
                {
                    "id": new_id("prf"),
                    "user_id": user_id,
                    "preferences": merged,
                }
            )
        else:
            self.profile_repo.update(profile.id, {"preferences": merged, "updated_at": utc_now_iso()})
        return self.get_profile(user_id)

    def get_session_summary(self, session_id: str) -> Optional[str]:
        summaries = self.summary_repo.list_by_session(session_id, limit=1)
        return summaries[0].summary if summaries else None