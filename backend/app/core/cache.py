"""Tiny JSON cache on top of Redis with a no-op fallback.

Every helper silently no-ops when Redis is unavailable, so callers never branch
on the cache and local/dev keeps working without Docker.
"""

from __future__ import annotations

import json
from typing import Any, Optional

from app.core.redis_client import get_redis

DEFAULT_TTL_SECONDS = 300


def cache_get_json(key: str) -> Optional[Any]:
    client = get_redis()
    if client is None:
        return None
    try:
        raw = client.get(key)
    except Exception:
        return None
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None


def cache_set_json(key: str, value: Any, ttl: int = DEFAULT_TTL_SECONDS) -> None:
    client = get_redis()
    if client is None:
        return
    try:
        client.set(key, json.dumps(value, ensure_ascii=False, default=str), ex=ttl)
    except Exception:
        return
