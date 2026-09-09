"""Unit tests for the Redis JSON cache (no real Redis required)."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/ for `app`

from app.core import cache as cache_module


class _FakeRedis:
    def __init__(self):
        self.store = {}

    def get(self, key):
        return self.store.get(key)

    def set(self, key, value, ex=None):
        self.store[key] = value


class RedisCacheTest(unittest.TestCase):
    def test_cache_noop_when_redis_unavailable(self):
        with patch.object(cache_module, "get_redis", return_value=None):
            self.assertIsNone(cache_module.cache_get_json("k"))
            cache_module.cache_set_json("k", {"a": 1})  # must not raise

    def test_cache_roundtrip_with_redis(self):
        fake = _FakeRedis()
        with patch.object(cache_module, "get_redis", return_value=fake):
            cache_module.cache_set_json("k", {"a": 1, "b": "中文"})
            self.assertEqual(cache_module.cache_get_json("k"), {"a": 1, "b": "中文"})

    def test_cache_get_invalid_json_returns_none(self):
        fake = _FakeRedis()
        fake.store["bad"] = "not json{"
        with patch.object(cache_module, "get_redis", return_value=fake):
            self.assertIsNone(cache_module.cache_get_json("bad"))


if __name__ == "__main__":
    unittest.main()
