"""Доменная сущность — Recipient."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


class Recipient(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(default_factory=uuid4)
    phone: str | None = None
    email: str | None = None
    preferences: dict[str, Any] = Field(default_factory=dict)
    timezone: str = "UTC"
    created_at: datetime | None = None
    updated_at: datetime | None = None
