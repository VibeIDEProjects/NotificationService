"""Mock email-провайдер. Задержка и уровень ошибок настраиваются через ENV."""

from __future__ import annotations

import asyncio
import random

from app.contracts.provider import Provider
from app.core.config import settings
from app.domain.errors import ProviderException
from app.domain.notification import Notification


class MockEmailProvider(Provider):
    def __init__(self, latency_ms: int | None = None, error_rate: float | None = None) -> None:
        self._latency_ms = latency_ms if latency_ms is not None else settings.mock_email_latency_ms
        self._error_rate = error_rate if error_rate is not None else settings.mock_email_error_rate

    def name(self) -> str:
        return "mock_email"

    async def send(self, notification: Notification) -> str:
        if self._latency_ms > 0:
            await asyncio.sleep(self._latency_ms / 1000.0)
        if random.random() < self._error_rate:
            raise ProviderException("mock_email: simulated failure")
        return f"mock_email_{random.getrandbits(64):016x}"
