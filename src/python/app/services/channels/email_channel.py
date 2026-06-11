"""Реализация email-канала."""

from __future__ import annotations

from app.contracts.provider import Provider
from app.services.channels.base_channel import BaseChannel


class EmailChannel(BaseChannel):
    def __init__(self, providers: list[Provider]) -> None:
        super().__init__(providers=providers, name="email")
