"""In-memory IdempotencyStore для интеграционных тестов."""

from __future__ import annotations

import json
import threading
from typing import Any


class InMemoryIdempotencyStore:
    """Async-совместимая замена RedisIdempotencyStore.

    Хранит reservation и response-payload в двух разных словарях и
    имитирует семантику SET ... NX EX через ``setdefault``. TTL не
    учитывается (время жизни процесса = время жизни теста).
    """

    def __init__(self) -> None:
        self._reserved: dict[str, str] = {}
        self._responses: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self._reserved.clear()
            self._responses.clear()

    async def reserve(self, key: str, payload_hash: str, ttl: int) -> bool:
        with self._lock:
            if key in self._reserved:
                return False
            self._reserved[key] = payload_hash
            return True

    async def store(self, key: str, response: dict[str, Any], ttl: int) -> None:
        with self._lock:
            self._responses[key] = json.loads(json.dumps(response))

    async def fetch(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            value = self._responses.get(key)
            return json.loads(json.dumps(value)) if value is not None else None

    async def release(self, key: str) -> None:
        with self._lock:
            self._reserved.pop(key, None)
