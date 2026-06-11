"""Реализация SMS-канала."""

from __future__ import annotations

from app.contracts.provider import Provider
from app.services.channels.base_channel import BaseChannel


class SmsChannel(BaseChannel):
    def __init__(self, providers: list[Provider]) -> None:
        super().__init__(providers=providers, name="sms")
