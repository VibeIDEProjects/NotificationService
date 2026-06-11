"""Plug-in контракт канала доставки (sms / email / push)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.domain.notification import Notification


@dataclass(frozen=True, slots=True)
class DispatchResult:
    success: bool
    provider_name: str | None = None
    provider_message_id: str | None = None
    error: str | None = None

    @classmethod
    def ok(cls, provider_name: str, provider_message_id: str | None = None) -> "DispatchResult":
        return cls(success=True, provider_name=provider_name, provider_message_id=provider_message_id)

    @classmethod
    def fail(cls, error: str) -> "DispatchResult":
        return cls(success=False, error=error)


class Channel(Protocol):
    def name(self) -> str: ...

    async def send(self, notification: Notification) -> DispatchResult: ...
