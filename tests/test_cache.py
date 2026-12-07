import sys
import os

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../src")))

import pytest
from services.cache import RedisCache


def test_cache_make_key_deterministic_and_isolated():
    cache = RedisCache(key_prefix="docintel")
    key1 = cache.make_key("search", {"query": "RAG architecture", "top_k": 5})
    key2 = cache.make_key("search", {"top_k": 5, "query": "RAG architecture"})
    key3 = cache.make_key("qa", {"query": "RAG architecture", "top_k": 5})

    assert key1 == key2
    assert key1 != key3
    assert key1.startswith("docintel:search:")


@pytest.mark.asyncio
async def test_cache_graceful_degradation_when_redis_unavailable():
    # Kết nối tới port không tồn tại để kiểm tra API không bị crash khi Redis tắt
    cache = RedisCache()
    cache.client = cache.client.__class__(
        host="127.0.0.1", port=6399, decode_responses=True, socket_connect_timeout=0.1, socket_timeout=0.1
    )

    assert await cache.get_json("docintel:search:missing") is None
    assert await cache.set_json("docintel:search:missing", {"ok": True}) is False
    assert await cache.invalidate_all() == 0
