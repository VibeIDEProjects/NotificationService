"""Перевод комментариев в Python-файлах: services/channels/ + services/providers/."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "python" / "app"


def write(rel: str, content: str) -> None:
    p = SRC / rel
    p.write_text(content, encoding="utf-8")
    print(f"OK: {p.relative_to(ROOT)} ({p.stat().st_size} B)")


# --- app/services/channels/base_channel.py ---
write("services/channels/base_channel.py", '''"""Общая логика отправки для всех каналов."""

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

    def send(self, notification: Notification) -> DispatchResult:
        if not self._providers:
            return DispatchResult.fail(f"No providers configured for channel {self._name}")

        last_error: str | None = None
        for provider in self._providers:
            try:
                message_id = provider.send(notification)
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
''')


# --- app/services/channels/channel_registry.py ---
write("services/channels/channel_registry.py", '''"""Реестр каналов — резолвит канал по имени и отправляет через сконфигурированную цепочку провайдеров."""

from __future__ import annotations

from app.contracts.channel import Channel
from app.core.config import settings
from app.services.channels.email_channel import EmailChannel
from app.services.channels.sms_channel import SmsChannel


def _build_provider(channel: str, name: str):
    from app.core.dependencies import get_provider
    return get_provider(channel, name)


class ChannelRegistry:
    _channels: dict[str, Channel] | None = None

    @classmethod
    def get(cls, name: str) -> Channel:
        cls._ensure_loaded()
        if name not in cls._channels:  # type: ignore[operator]
            raise ValueError(f"Channel not registered: {name}")
        return cls._channels[name]  # type: ignore[index]

    @classmethod
    def has(cls, name: str) -> bool:
        cls._ensure_loaded()
        return name in (cls._channels or {})

    @classmethod
    def names(cls) -> list[str]:
        cls._ensure_loaded()
        return list((cls._channels or {}).keys())

    @classmethod
    def _ensure_loaded(cls) -> None:
        if cls._channels is not None:
            return
        cls._channels = {}
        for ch in settings.channel_list:
            if ch == "sms":
                providers = [_build_provider("sms", n) for n in settings.sms_provider_chain]
                cls._channels[ch] = SmsChannel(providers)
            elif ch == "email":
                providers = [_build_provider("email", n) for n in settings.email_provider_chain]
                cls._channels[ch] = EmailChannel(providers)
''')


# --- app/services/channels/email_channel.py ---
write("services/channels/email_channel.py", '''"""Реализация email-канала."""

from __future__ import annotations

from app.contracts.provider import Provider
from app.services.channels.base_channel import BaseChannel


class EmailChannel(BaseChannel):
    def __init__(self, providers: list[Provider]) -> None:
        super().__init__(providers=providers, name="email")
''')


# --- app/services/channels/sms_channel.py ---
write("services/channels/sms_channel.py", '''"""Реализация SMS-канала."""

from __future__ import annotations

from app.contracts.provider import Provider
from app.services.channels.base_channel import BaseChannel


class SmsChannel(BaseChannel):
    def __init__(self, providers: list[Provider]) -> None:
        super().__init__(providers=providers, name="sms")
''')


# --- app/services/providers/mock_email_provider.py ---
write("services/providers/mock_email_provider.py", '''"""Mock email-провайдер. Задержка и уровень ошибок настраиваются через ENV."""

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
''')


# --- app/services/providers/mock_sms_provider.py ---
write("services/providers/mock_sms_provider.py", '''"""Mock SMS-провайдер. Задержка и уровень ошибок настраиваются через ENV."""

from __future__ import annotations

import asyncio
import random

from app.contracts.provider import Provider
from app.core.config import settings
from app.domain.errors import ProviderException
from app.domain.notification import Notification


class MockSmsProvider(Provider):
    def __init__(self, latency_ms: int | None = None, error_rate: float | None = None) -> None:
        self._latency_ms = latency_ms if latency_ms is not None else settings.mock_sms_latency_ms
        self._error_rate = error_rate if error_rate is not None else settings.mock_sms_error_rate

    def name(self) -> str:
        return "mock_sms"

    async def send(self, notification: Notification) -> str:
        if self._latency_ms > 0:
            await asyncio.sleep(self._latency_ms / 1000.0)
        if random.random() < self._error_rate:
            raise ProviderException("mock_sms: simulated failure")
        return f"mock_sms_{random.getrandbits(64):016x}"
''')
