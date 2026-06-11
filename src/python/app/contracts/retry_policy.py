"""Контракт политики ретраев."""

from __future__ import annotations

from typing import Protocol


class RetryPolicy(Protocol):
    def delay_ms(self, attempt: int) -> int: ...

    def max_attempts(self) -> int: ...

    def should_give_up(self, attempt: int) -> bool: ...
