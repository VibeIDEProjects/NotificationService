"""Реализация PriorityResolver по умолчанию."""

from __future__ import annotations

from app.contracts.priority_resolver import PriorityResolver
from app.core.config import settings
from app.domain.priority import Priority


class DefaultPriorityResolver(PriorityResolver):
    def topic_for(self, priority: Priority) -> str:
        return f"{settings.notifications_topic_prefix}.{priority.value}"

    def routing_key_for(self, priority: Priority) -> str:
        return priority.value
