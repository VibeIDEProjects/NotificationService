"""IT-7: token-bucket rate limiter через Redis Lua.

Заменяет fixed-window (``RedisRateLimiter.try_acquire`` на ``INCR/EXPIRE``).
Token-bucket сглаживает rate: разрешает всплески в рамках ``capacity``,
но не больше ``refill_rate`` токенов/сек в среднем.

Алгоритм (атомарно в Lua):
    local bucket = redis.call('HMGET', key, 'tokens', 'ts')
    tokens = tonumber(bucket[1]) or capacity
    ts = tonumber(bucket[2]) or now
    local elapsed = max(0, now - ts)
    tokens = min(capacity, tokens + elapsed * refill_rate)
    local allowed = 0
    if tokens >= cost then
        tokens = tokens - cost
        allowed = 1
    end
    redis.call('HMSET', key, 'tokens', tokens, 'ts', now)
    redis.call('EXPIRE', key, ceil(capacity / refill_rate) + 1)
    return allowed

Плюсы перед fixed-window:
  - Никаких всплесков на границах окна.
  - Позволяет ``burst = capacity`` токенов сразу, затем refill
    с фиксированной скоростью.

Включается через ``NOTIFICATIONS_RATE_LIMITER=token_bucket``.
Default остаётся ``fixed_window`` — backward-compat с уже настроенным
продакшном.
"""

from __future__ import annotations

import math
import time
from typing import Any

import redis.asyncio as redis

from app.contracts.rate_limiter import RateLimiter
from app.core.config import settings
from app.observability import metrics as obs

# Lua: atomic refill + acquire. Возвращает 1 если токен взят, иначе 0.
# KEYS[1] = bucket key, ARGV = (capacity, refill_rate, cost, now, ttl)
_LUA_TOKEN_BUCKET = """
local capacity = tonumber(ARGV[1])
local refill_rate = tonumber(ARGV[2])
local cost = tonumber(ARGV[3])
local now = tonumber(ARGV[4])
local ttl = tonumber(ARGV[5])
local stored = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local tokens = tonumber(stored[1])
local ts = tonumber(stored[2])
if tokens == nil then
    tokens = capacity
    ts = now
end
local elapsed = math.max(0, now - ts)
tokens = math.min(capacity, tokens + elapsed * refill_rate)
local allowed = 0
if tokens >= cost then
    tokens = tokens - cost
    allowed = 1
end
redis.call('HMSET', KEYS[1], 'tokens', tokens, 'ts', now)
redis.call('EXPIRE', KEYS[1], ttl)
return allowed
"""


class RedisTokenBucketRateLimiter(RateLimiter):
    """Rate limiter на token-bucket алгоритме (Redis + Lua).

    Семантика ``try_acquire`` совпадает с ``RedisRateLimiter``:
    возвращает ``True`` если токен взят, ``False`` если bucket
    исчерпан. Отличие — ``window_seconds`` интерпретируется как
    период полного refill (то есть ``refill_rate = max_tokens /
    window_seconds``).
    """

    def __init__(self, client: redis.Redis | None = None) -> None:
        self._client = client or redis.Redis(
            host=settings.redis_host,
            port=settings.redis_port,
            password=settings.redis_password or None,
            db=settings.redis_db,
        )
        self._script = self._client.register_script(_LUA_TOKEN_BUCKET)

    async def try_acquire(
        self,
        bucket: str,
        max_tokens: int,
        window_seconds: int,
        cost: int = 1,
    ) -> bool:
        refill_rate = max_tokens / max(window_seconds, 1)
        # TTL: capacity / refill_rate = max_tokens / (max_tokens / window) = window
        # +1 сек запас на clock skew.
        ttl = max(window_seconds + 1, 2)
        now = time.time()
        key = f"rl_tb:{bucket}"
        result = await self._script(
            keys=[key],
            args=[max_tokens, refill_rate, cost, now, ttl],
        )
        allowed = bool(int(result))
        if not allowed:
            obs.record_rate_limited(limiter="token_bucket", bucket=bucket)
        return allowed


def in_memory_token_bucket(
    capacity: int, refill_rate_per_sec: float
) -> dict[str, Any]:
    """In-memory token-bucket для тестов. Возвращает объект с методом ``acquire``.

    Поведение идентично Redis-реализации в пределах одного процесса.
    Используется в unit-тестах, не требует Redis.
    """
    state = {"tokens": float(capacity), "ts": time.time()}

    def acquire(cost: int = 1) -> bool:
        now = time.time()
        elapsed = max(0.0, now - state["ts"])
        state["tokens"] = min(float(capacity), state["tokens"] + elapsed * refill_rate_per_sec)
        state["ts"] = now
        if state["tokens"] >= cost:
            state["tokens"] -= cost
            return True
        return False

    return {"acquire": acquire, "state": state}
