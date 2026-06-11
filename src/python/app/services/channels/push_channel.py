"""Реализация push-канала (IT-2)."""

from __future__ import annotations

from app.contracts.provider import Provider
from app.services.channels.base_channel import BaseChannel


class PushChannel(BaseChannel):
    def __init__(self, providers: list[Provider]) -> None:
        super().__init__(providers=providers, name="push")
