"""Rate limiter поверх Redis с fixed-window стратегией."""

from __future__ import annotations

import time

import redis.asyncio as redis

from app.contracts.rate_limiter import RateLimiter
from app.core.config import settings


class RedisRateLimiter(RateLimiter):
    def __init__(self, client: redis.Redis | None = None) -> None:
        self._client = client or redis.Redis(
            host=settings.redis_host,
            port=settings.redis_port,
            password=settings.redis_password or None,
            db=settings.redis_db,
        )

    async def try_acquire(self, bucket: str, max_tokens: int, window_seconds: int) -> bool:
        window = int(time.time() // window_seconds)
        key = f"ratelimit:{bucket}:{window}"
        count = await self._client.incr(key)
        if count == 1:
            await self._client.expire(key, window_seconds)
        return count <= max_tokens
