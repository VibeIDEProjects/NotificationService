"""Жизненный цикл уведомления."""

from __future__ import annotations

from enum import StrEnum


class Status(StrEnum):
    QUEUED = "queued"
    SENT = "sent"
    DELIVERED = "delivered"
    FAILED = "failed"
    # IT-8: явный компенсирующий переход. Отмена возможна только из
    # ``queued`` (когда ``scheduled_at`` ещё не наступил). Попытка
    # отменить ``sent``/``delivered``/``failed`` — 409.
    CANCELLED = "cancelled"

    @property
    def is_terminal(self) -> bool:
        return self in (Status.DELIVERED, Status.FAILED, Status.CANCELLED)

    def can_transition_to(self, next_status: "Status") -> bool:
        return (self, next_status) in {
            (Status.QUEUED, Status.SENT),
            (Status.QUEUED, Status.FAILED),
            (Status.QUEUED, Status.CANCELLED),
            (Status.SENT, Status.DELIVERED),
            (Status.SENT, Status.FAILED),
        }
