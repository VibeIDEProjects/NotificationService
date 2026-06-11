"""Plug-in контракт брокера сообщений (Protocol)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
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


# Handler signature: (envelope, broker, topic) -> Awaitable[None]
BrokerHandler = Callable[[MessageEnvelope, "MessageBroker", str], Awaitable[None]]


class MessageBroker(Protocol):
    async def publish(
        self,
        topic: str,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> None: ...

    async def consume(
        self,
        topics: list[str],
        handler: BrokerHandler,
    ) -> None: ...

    def ack(self, topic: str, message_id: str) -> None: ...

    def nack(self, topic: str, message_id: str, requeue: bool = False) -> None: ...

    # O-2: operational methods for the DLQ CLI. Optional - Protocol is
    # not runtime-checked; if a broker does not implement them, the CLI
    # prints a clear message and the operator uses a broker-native tool.

    async def peek(self, topic: str, limit: int = 10) -> list[MessageEnvelope]:
        """Read up to ``limit`` recent messages from ``topic`` (DLQ).

        Kafka: ``consumer.poll`` with ``auto.offset.reset=earliest``
        and ``seek_to_end - limit``. RabbitMQ: ``basic_get`` N times.
        Not for production traffic: only for CLI inspection.
        """
        raise NotImplementedError

    async def get(self, topic: str, message_id: str) -> MessageEnvelope | None:
        """Fetch one message by ``message_id``. Used by retry flow."""
        raise NotImplementedError

    async def purge(self, topic: str) -> int:
        """Delete all messages from ``topic``. Returns the count."""
        raise NotImplementedError
