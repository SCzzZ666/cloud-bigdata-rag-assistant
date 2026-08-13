"""Memory system (Sprint 4).

Short-term memory  : sliding window of recent messages per session.
Long-term memory   : structured user profile + searchable memory_items.
Only relevant memory enters the prompt (plan principle).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from app.models import MessageModel, SessionModel
from app.repositories import (
    MemoryItemRepository,
    MessageRepository,
    SessionSummaryRepository,
    SessionRepository,
    UserProfileRepository,
    new_id,
)
from rag.text_splitter import tokenize_for_bm25

# Token budget for short-term context injected into the prompt.
SHORT_TERM_MAX_MESSAGES = 6
SHORT_TERM_TOKEN_BUDGET = 900
LONG_TERM_MAX_ITEMS = 5


def _token_count(text: str) -> int:
    return len(tokenize_for_bm25(text))


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def save_message(session_id: str, role: str, content: str) -> MessageModel:
    """Persist one turn into short-term memory."""
    return MessageRepository().create(
        {
            "id": new_id("msg"),
            "session_id": session_id,
            "role": role,
            "content": content,
            "token_count": _token_count(content),
            "created_at": _utc_now(),
        }
    )


def build_short_term_context(session_id: str) -> list[dict[str, str]]:
    """Sliding-window + token-budget trimmed recent conversation."""
    if not session_id:
        return []
    messages = MessageRepository().list_by_session(session_id, limit=SHORT_TERM_MAX_MESSAGES)
    context: list[dict[str, str]] = []
    budget = 0
    for message in reversed(messages):
        tokens = message.token_count or _token_count(message.content)
        if budget + tokens > SHORT_TERM_TOKEN_BUDGET:
            continue
        budget += tokens
        context.append({"role": message.role, "content": message.content})
        if len(context) >= SHORT_TERM_MAX_MESSAGES:
            break
    context.reverse()
    return context


def build_long_term_context(user_id: Optional[str], question: str) -> list[dict[str, Any]]:
    """Retrieve relevant long-term memory items for the current question."""
    if not user_id:
        return []

    query_tokens = set(tokenize_for_bm25(question))
    items = MemoryItemRepository().list_by_user(user_id, limit=100)
    relevant: list[dict[str, Any]] = []
    for item in items:
        content = str(item.content or "")
        tokens = set(tokenize_for_bm25(content))
        if not query_tokens or not tokens:
            continue
        overlap = len(query_tokens & tokens) / len(query_tokens)
        if overlap >= 0.1:
            relevant.append(
                {
                    "item_type": item.item_type,
                    "content": content,
                    "overlap": round(overlap, 3),
                }
            )
        if len(relevant) >= LONG_TERM_MAX_ITEMS:
            break

    profile = UserProfileRepository().get_by_user(user_id)
    if profile is not None and profile.preferences:
        relevant.insert(
            0,
            {
                "item_type": "profile",
                "content": f"用户偏好：{'、'.join(f'{k}={v}' for k, v in profile.preferences.items())}",
                "overlap": 1.0,
            },
        )
    return relevant


def get_session_summary(session_id: str) -> Optional[str]:
    summaries = SessionSummaryRepository().list_by_session(session_id, limit=1)
    return summaries[0].summary if summaries else None


def update_session_summary(session_id: str, new_text: str) -> None:
    """Extend or create the rolling session summary (deterministic rollup)."""
    previous = get_session_summary(session_id)
    combined = f"{previous} {new_text}".strip() if previous else new_text.strip()
    if not combined:
        return
    if len(combined) > 800:
        combined = combined[-800:]

    repo = SessionSummaryRepository()
    existing = repo.list_by_session(session_id, limit=1)
    if existing:
        summary = existing[0]
        repo.update(summary.id, {"summary": combined, "token_count": _token_count(combined)})
    else:
        repo.create(
            {
                "id": new_id("sum"),
                "session_id": session_id,
                "summary": combined,
                "token_count": _token_count(combined),
                "created_at": _utc_now(),
            }
        )


def ensure_session(session_id: str, user_id: Optional[str] = None) -> None:
    """Idempotently ensure the session row exists (for memory persistence)."""
    if not session_id:
        return
    repo = SessionRepository()
    if repo.exists(session_id):
        return
    repo.create(
        {
            "id": session_id,
            "user_id": user_id,
            "title": "Agent 会话",
            "state": "active",
        }
    )