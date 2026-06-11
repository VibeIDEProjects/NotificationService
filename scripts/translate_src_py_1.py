"""Перевод комментариев в Python-файлах: domain/ + contracts/."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "python" / "app"


def write(rel: str, content: str) -> None:
    p = SRC / rel
    p.write_text(content, encoding="utf-8")
    print(f"OK: {p.relative_to(ROOT)} ({p.stat().st_size} B)")


# --- app/domain/notification.py ---
write("domain/notification.py", '''"""Доменная сущность — Notification."""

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
''')


# --- app/domain/priority.py ---
write("domain/priority.py", '''"""Приоритет определяет routing key/топик и размер пула консьюмеров."""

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
''')


# --- app/domain/status.py ---
write("domain/status.py", '''"""Жизненный цикл уведомления."""

from __future__ import annotations

from enum import StrEnum


class Status(StrEnum):
    QUEUED = "queued"
    SENT = "sent"
    DELIVERED = "delivered"
    FAILED = "failed"

    @property
    def is_terminal(self) -> bool:
        return self in (Status.DELIVERED, Status.FAILED)

    def can_transition_to(self, next_status: "Status") -> bool:
        return (self, next_status) in {
            (Status.QUEUED, Status.SENT),
            (Status.QUEUED, Status.FAILED),
            (Status.SENT, Status.DELIVERED),
            (Status.SENT, Status.FAILED),
        }
''')


# --- app/domain/errors.py ---
write("domain/errors.py", '''"""Доменные ошибки."""


class ProviderException(RuntimeError):
    """Выбрасывается провайдером при временной или постоянной ошибке."""
''')


# --- app/domain/recipient.py ---
write("domain/recipient.py", '''"""Доменная сущность — Recipient."""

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
''')


# --- app/contracts/channel.py ---
write("contracts/channel.py", '''"""Подключаемый контракт канала доставки."""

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

    def send(self, notification: Notification) -> DispatchResult: ...
''')


# --- app/contracts/idempotency_store.py ---
write("contracts/idempotency_store.py", '''"""Контракт хранилища идемпотентности."""

from __future__ import annotations

from typing import Any, Protocol


class IdempotencyStore(Protocol):
    def reserve(self, key: str, payload_hash: str, ttl: int) -> bool: ...

    def store(self, key: str, response: dict[str, Any], ttl: int) -> None: ...

    def fetch(self, key: str) -> dict[str, Any] | None: ...

    def release(self, key: str) -> None: ...
''')


# --- app/contracts/message_broker.py ---
write("contracts/message_broker.py", '''"""Подключаемый контракт брокера сообщений (Protocol)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class MessageEnvelope:
    broker: str
    topic: str
    message_id: str
    headers: dict[str, str]
    payload: dict[str, Any]
    raw: Any = None


class MessageBroker(Protocol):
    def publish(
        self,
        topic: str,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> None: ...

    def consume(
        self,
        topics: list[str],
        handler: Callable[[MessageEnvelope, "MessageBroker", str], None],
    ) -> None: ...

    def ack(self, topic: str, message_id: str) -> None: ...

    def nack(self, topic: str, message_id: str, requeue: bool = False) -> None: ...
''')


# --- app/contracts/priority_resolver.py ---
write("contracts/priority_resolver.py", '''"""Контракт резолвера приоритетов."""

from __future__ import annotations

from typing import Protocol

from app.domain.priority import Priority


class PriorityResolver(Protocol):
    def topic_for(self, priority: Priority) -> str: ...

    def routing_key_for(self, priority: Priority) -> str: ...
''')


# --- app/contracts/provider.py ---
write("contracts/provider.py", '''"""Подключаемый контракт транспортного провайдера."""

from __future__ import annotations

from typing import Protocol

from app.domain.notification import Notification


class Provider(Protocol):
    def name(self) -> str: ...

    def send(self, notification: Notification) -> str:
        """Отправляет уведомление через шлюз.

        Возвращает provider_message_id.
        Бросает ProviderException при временной или постоянной ошибке.
        """
        raise NotImplementedError
''')


# --- app/contracts/rate_limiter.py ---
write("contracts/rate_limiter.py", '''"""Контракт ограничителя частоты."""

from __future__ import annotations

from typing import Protocol


class RateLimiter(Protocol):
    def try_acquire(self, bucket: str, max_tokens: int, window_seconds: int) -> bool: ...
''')


# --- app/contracts/retry_policy.py ---
write("contracts/retry_policy.py", '''"""Контракт политики ретраев."""

from __future__ import annotations

from typing import Protocol


class RetryPolicy(Protocol):
    def delay_ms(self, attempt: int) -> int: ...

    def max_attempts(self) -> int: ...

    def should_give_up(self, attempt: int) -> bool: ...
''')
