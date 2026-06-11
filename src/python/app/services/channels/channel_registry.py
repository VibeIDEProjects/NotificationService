"""Реестр каналов — резолвит канал по имени и отправляет через сконфигурированную цепочку провайдеров."""

from __future__ import annotations

from app.contracts.channel import Channel
from app.core.config import settings
from app.services.channels.email_channel import EmailChannel
from app.services.channels.push_channel import PushChannel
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
            elif ch == "push":
                providers = [_build_provider("push", n) for n in settings.push_provider_chain]
                cls._channels[ch] = PushChannel(providers)
