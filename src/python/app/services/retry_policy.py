"""Экспоненциальный backoff с верхней границей."""

from __future__ import annotations

from app.contracts.retry_policy import RetryPolicy


class ExponentialBackoffRetryPolicy(RetryPolicy):
    def __init__(self, max_attempts: int, base_delay_ms: int, max_delay_ms: int) -> None:
        self._max_attempts = max_attempts
        self._base_delay_ms = base_delay_ms
        self._max_delay_ms = max_delay_ms

    def delay_ms(self, attempt: int) -> int:
        delay = self._base_delay_ms * (2 ** (attempt - 1))
        return min(delay, self._max_delay_ms)

    def max_attempts(self) -> int:
        return self._max_attempts

    def should_give_up(self, attempt: int) -> bool:
        return attempt > self._max_attempts
