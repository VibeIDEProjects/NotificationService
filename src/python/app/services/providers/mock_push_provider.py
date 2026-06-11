"""Mock push-провайдер (IT-2).

Имитирует отправку push-уведомления через FCM/SberPush/APNs.
Задержка и уровень ошибок настраиваются через ENV
(``MOCK_PUSH_LATENCY_MS`` / ``MOCK_PUSH_ERROR_RATE``).

Ожидаемая форма ``payload``:
    {
        "title":   str,   # заголовок уведомления (опционально)
        "body":    str,   # тело уведомления (опционально)
        "data":    dict,  # произвольные данные (опционально)
        "device_token": str,  # куда слать (обязательно в проде; в моке не используется)
    }

Реальные провайдеры (FCM, SberPush, APNs) добавляются по образцу
``MockSmsProvider`` через ``app.core.dependencies.get_provider``.
"""

from __future__ import annotations

import asyncio
import random

from app.contracts.provider import Provider
from app.core.config import settings
from app.domain.errors import ProviderException
from app.domain.notification import Notification


class MockPushProvider(Provider):
    def __init__(self, latency_ms: int | None = None, error_rate: float | None = None) -> None:
        self._latency_ms = (
            latency_ms if latency_ms is not None else settings.mock_push_latency_ms
        )
        self._error_rate = (
            error_rate if error_rate is not None else settings.mock_push_error_rate
        )

    def name(self) -> str:
        return "mock_push"

    async def send(self, notification: Notification) -> str:
        if self._latency_ms > 0:
            await asyncio.sleep(self._latency_ms / 1000.0)
        if random.random() < self._error_rate:
            raise ProviderException("mock_push: simulated failure")
        # Provider message id формата FCM: обычно длинный hex-токен.
        return f"mock_push_{random.getrandbits(128):032x}"
