"""Optional Redis client with graceful fallback.

Redis is used for caching / short-term state / distributed locks. When Redis is
not configured or unreachable, ``get_redis()`` returns ``None`` and every
consumer must treat that as a no-op, so the project keeps running locally
without Docker.

``redis`` is imported lazily inside :func:`get_redis` so importing this module
never fails when the optional dependency is missing.
"""

from __future__ import annotations

from typing import Any, Optional

from app.core.settings import settings

_client: Optional[Any] = None
_checked = False


def get_redis() -> Optional[Any]:
    """Return a shared Redis client, or ``None`` when Redis is unavailable."""
    global _client, _checked
    if _checked:
        return _client
    _checked = True
    try:
        import redis as redis_lib

        client = redis_lib.Redis.from_url(
            settings.redis_url,
            socket_connect_timeout=2,
            socket_timeout=2,
            decode_responses=True,
        )
        client.ping()
        _client = client
    except Exception:
        _client = None
    return _client


def reset_redis() -> None:
    """Reset the cached client (used by tests to simulate an unreachable Redis)."""
    global _client, _checked
    _client = None
    _checked = False
