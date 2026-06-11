"""Контракт ограничителя частоты."""

from __future__ import annotations

from typing import Protocol


class RateLimiter(Protocol):
    def try_acquire(self, bucket: str, max_tokens: int, window_seconds: int) -> bool: ...
