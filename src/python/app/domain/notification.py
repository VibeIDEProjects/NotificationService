"""Доменная сущность — Notification."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from app.domain.priority import Priority
from app.domain.status import Status


class Notification(BaseModel):
    model_config = ConfigDict(from_attributes=True, use_enum_values=False)

    id: UUID = Field(default_factory=uuid4)
    recipient_id: UUID
    channel: str
    priority: Priority
    payload: dict[str, Any]
    idempotency_key: UUID | None = None
    status: Status = Status.QUEUED
    provider: str | None = None
    attempts: int = 0
    last_error: str | None = None
    provider_message_id: str | None = None
    scheduled_at: datetime | None = None
    sent_at: datetime | None = None
    delivered_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None

    def to_outbox_payload(self) -> dict[str, Any]:
        return {
            "notification_id": str(self.id),
            "recipient_id": str(self.recipient_id),
            "channel": self.channel,
            "priority": self.priority.value,
            "payload": self.payload,
        }
