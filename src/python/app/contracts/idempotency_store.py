"""Контракт хранилища идемпотентности."""

from __future__ import annotations

from typing import Any, Protocol


class IdempotencyStore(Protocol):
    def reserve(self, key: str, payload_hash: str, ttl: int) -> bool: ...

    def store(self, key: str, response: dict[str, Any], ttl: int) -> None: ...

    def fetch(self, key: str) -> dict[str, Any] | None: ...

    def release(self, key: str) -> None: ...
