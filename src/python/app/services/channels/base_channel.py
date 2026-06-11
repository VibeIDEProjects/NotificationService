"""Общая логика доставки для всех каналов: перебор цепочки
провайдеров, fallback на следующий при ProviderException."""

from __future__ import annotations

import logging

from app.contracts.channel import Channel, DispatchResult
from app.contracts.provider import Provider
from app.domain.errors import ProviderException
from app.domain.notification import Notification

log = logging.getLogger(__name__)


class BaseChannel(Channel):
    def __init__(self, providers: list[Provider], name: str) -> None:
        self._providers = providers
        self._name = name

    def name(self) -> str:
        return self._name

    async def send(self, notification: Notification) -> DispatchResult:
        if not self._providers:
            return DispatchResult.fail(f"No providers configured for channel {self._name}")

        last_error: str | None = None
        for provider in self._providers:
            try:
                message_id = await provider.send(notification)
                log.info(
                    "notification.sent",
                    extra={
                        "notification_id": str(notification.id),
                        "channel": self._name,
                        "provider": provider.name(),
                    },
                )
                return DispatchResult.ok(provider.name(), message_id)
            except ProviderException as e:
                last_error = str(e)
                log.warning(
                    "notification.provider_failed",
                    extra={
                        "notification_id": str(notification.id),
                        "channel": self._name,
                        "provider": provider.name(),
                        "error": last_error,
                    },
                )

        return DispatchResult.fail(last_error or "all providers failed")
