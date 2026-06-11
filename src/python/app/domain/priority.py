"""Приоритет определяет routing key/топик и размер пула консьюмеров."""

from __future__ import annotations

from enum import IntEnum, StrEnum


class Priority(StrEnum):
    TRANSACTIONAL = "transactional"
    CRITICAL = "critical"
    MARKETING = "marketing"

    @property
    def weight(self) -> int:
        return int(PriorityWeight[self.name])

    @property
    def topic_key(self) -> str:
        return self.value


class PriorityWeight(IntEnum):
    TRANSACTIONAL = 100
    CRITICAL = 50
    MARKETING = 10
