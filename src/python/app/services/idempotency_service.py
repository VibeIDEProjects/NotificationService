"""IdempotencyStore поверх Redis."""

from __future__ import annotations

import json
from typing import Any

import redis.asyncio as redis

from app.contracts.idempotency_store import IdempotencyStore
from app.core.config import settings


class RedisIdempotencyStore(IdempotencyStore):
    _RESERVED = ":reserved"
    _RESPONSE = ":response"

    def __init__(self, client: redis.Redis | None = None) -> None:
        self._client = client or redis.Redis(
            host=settings.redis_host,
            port=settings.redis_port,
            password=settings.redis_password or None,
            db=settings.redis_db,
        )

    async def reserve(self, key: str, payload_hash: str, ttl: int) -> bool:
        reservation_key = key + self._RESERVED
        result = await self._client.set(reservation_key, payload_hash, ex=ttl, nx=True)
        return bool(result)

    async def store(self, key: str, response: dict[str, Any], ttl: int) -> None:
        await self._client.set(
            key + self._RESPONSE,
            json.dumps(response),
            ex=ttl,
        )

    async def fetch(self, key: str) -> dict[str, Any] | None:
        raw = await self._client.get(key + self._RESPONSE)
        if raw is None:
            return None
        return json.loads(raw)

    async def release(self, key: str) -> None:
        await self._client.delete(key + self._RESERVED)
