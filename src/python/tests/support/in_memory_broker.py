"""In-memory MessageBroker для интеграционных тестов.

Хранит каждое опубликованное сообщение и доставляет его синхронно
одному consumer-вызову. Ведёт себя как маленький брокер: сообщения с
topic'ом из подписки consumer'а доставляются в порядке публикации;
сообщения с другими topic'ами — сохраняются, но не доставляются.
"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field

from app.contracts.message_broker import BrokerHandler, MessageBroker, MessageEnvelope


@dataclass
class _StoredMessage:
    topic: str
    payload: dict
    headers: dict
    message_id: str = field(default_factory=lambda: str(uuid.uuid4()))


class InMemoryBroker(MessageBroker):
    def __init__(self) -> None:
        self._messages: list[_StoredMessage] = []
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self._messages.clear()

    @property
    def messages(self) -> list[dict]:
        with self._lock:
            return [
                {
                    "topic": m.topic,
                    "payload": m.payload,
                    "headers": m.headers,
                    "message_id": m.message_id,
                }
                for m in self._messages
            ]

    async def publish(
        self,
        topic: str,
        payload: dict,
        headers: dict[str, str] | None = None,
    ) -> None:
        with self._lock:
            self._messages.append(
                _StoredMessage(
                    topic=topic,
                    payload=payload,
                    headers=dict(headers or {}),
                    message_id=(headers or {}).get("message_id", str(uuid.uuid4())),
                )
            )

    async def consume(
        self,
        topics: list[str],
        handler: BrokerHandler,
    ) -> None:
        with self._lock:
            snapshot = list(self._messages)

        topic_set = set(topics)
        for msg in snapshot:
            if msg.topic not in topic_set:
                continue
            envelope = MessageEnvelope(
                broker="in-memory",
                topic=msg.topic,
                message_id=msg.message_id,
                headers=msg.headers,
                payload=msg.payload,
                raw=msg,
            )
            await handler(envelope, self, msg.topic)

    async def ack(self, topic: str, message_id: str) -> None:
        return None

    async def nack(self, topic: str, message_id: str, requeue: bool = False) -> None:
        return None

    async def peek(self, topic: str, limit: int = 10) -> list[MessageEnvelope]:
        """O-2: show last limit"\` messages from topic\`."""
        with self._lock:
            msgs = [m for m in self._messages if m.topic == topic][-limit:]
        return [
            MessageEnvelope(
                broker="in-memory",
                topic=m.topic,
                message_id=m.message_id,
                headers=m.headers,
                payload=m.payload,
                raw=None,
            )
            for m in msgs
        ]

    async def get(self, topic: str, message_id: str) -> MessageEnvelope | None:
        """O-2: fetch one message by message_id\`."""
        with self._lock:
            for m in self._messages:
                if m.topic == topic and m.message_id == message_id:
                    return MessageEnvelope(
                        broker="in-memory",
                        topic=m.topic,
                        message_id=m.message_id,
                        headers=m.headers,
                        payload=m.payload,
                        raw=None,
                    )
        return None

    async def purge(self, topic: str) -> int:
        """O-2: delete all messages from topic\`."""
        with self._lock:
            before = sum(1 for m in self._messages if m.topic == topic)
            self._messages = [m for m in self._messages if m.topic != topic]
        return before


def install_in_memory_broker(name: str = "kafka") -> InMemoryBroker:
    """Зарегистрировать свежий InMemoryBroker под именем ``name`` и вернуть его."""
    from app.services.brokers.broker_factory import BrokerFactory

    broker = InMemoryBroker()
    BrokerFactory.register(name, lambda: broker)
    return broker
