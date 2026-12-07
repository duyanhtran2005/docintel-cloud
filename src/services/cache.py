import hashlib
import json
import logging
import os
from typing import Any, Optional

import redis.asyncio as redis

logger = logging.getLogger(__name__)


class RedisCache:
    """
    Async Redis Cache Service với cơ chế Graceful Degradation:
    - Nếu Redis hoạt động -> tăng tốc truy vấn Search & QA xuống mức vài ms.
    - Nếu Redis gặp sự cố hoặc chưa bật -> tự động bỏ qua cache, không làm crash API.
    """

    def __init__(self, key_prefix: str = "docintel"):
        self.host = os.getenv("REDIS_HOST", "localhost")
        self.port = int(os.getenv("REDIS_PORT", "6379"))
        self.default_ttl = int(os.getenv("REDIS_CACHE_TTL", "300"))
        self.key_prefix = key_prefix
        self.client = redis.Redis(
            host=self.host,
            port=self.port,
            decode_responses=True,
            socket_connect_timeout=0.5,
            socket_timeout=0.5,
        )

    def make_key(self, namespace: str, payload: dict) -> str:
        """Tạo khóa cache chuẩn hóa từ payload truy vấn (SHA-256)."""
        raw = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        return f"{self.key_prefix}:{namespace}:{digest}"

    async def get_json(self, key: str) -> Optional[dict]:
        """Đọc JSON từ Redis. Trả về None nếu miss hoặc Redis không khả dụng."""
        try:
            raw = await self.client.get(key)
            if raw is None:
                return None
            return json.loads(raw)
        except Exception as e:
            logger.debug(f"Redis GET skipped ({key}): {e}")
            return None

    async def set_json(self, key: str, data: Any, ttl: Optional[int] = None) -> bool:
        """Ghi JSON vào Redis kèm TTL (mặc định 300s)."""
        try:
            expire = ttl if ttl is not None else self.default_ttl
            await self.client.setex(key, expire, json.dumps(data, ensure_ascii=False))
            return True
        except Exception as e:
            logger.debug(f"Redis SET skipped ({key}): {e}")
            return False

    async def invalidate_namespace(self, namespace: str) -> int:
        """Xóa toàn bộ cache thuộc 1 namespace (vd: 'search' hoặc 'qa') bằng SCAN an toàn."""
        pattern = f"{self.key_prefix}:{namespace}:*"
        deleted = 0
        try:
            keys = [k async for k in self.client.scan_iter(match=pattern, count=100)]
            if keys:
                deleted = await self.client.delete(*keys)
                logger.info(f"Đã vô hiệu hóa {deleted} cache keys cho pattern '{pattern}'.")
        except Exception as e:
            logger.debug(f"Redis INVALIDATE skipped ({pattern}): {e}")
        return deleted

    async def invalidate_all(self) -> int:
        """Xóa toàn bộ cache search & qa khi có tài liệu PDF mới được nạp."""
        total = 0
        for ns in ("search", "qa"):
            total += await self.invalidate_namespace(ns)
        return total
