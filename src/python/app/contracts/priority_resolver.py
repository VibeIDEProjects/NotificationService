"""Контракт резолвера приоритетов."""

from __future__ import annotations

from typing import Protocol

from app.domain.priority import Priority


class PriorityResolver(Protocol):
    def topic_for(self, priority: Priority) -> str: ...

    def routing_key_for(self, priority: Priority) -> str: ...
