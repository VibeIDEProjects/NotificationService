"""Перевод комментариев в Python-файлах: services/ + services/brokers/."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "python" / "app"


def write(rel: str, content: str) -> None:
    p = SRC / rel
    p.write_text(content, encoding="utf-8")
    print(f"OK: {p.relative_to(ROOT)} ({p.stat().st_size} B)")


# --- app/services/idempotency_service.py ---
write("services/idempotency_service.py", '''"""IdempotencyStore поверх Redis."""

from __future__ import annotations

import json
from typing import Any

import redis.asyncio as redis

from app.contracts.idempotency_store import IdempotencyStore
from app.core.config import settings


class RedisIdempotencyStore(IdempotencyStore):
    _RESERVED = ":reserved"
    _RESPONSE = ":response"

    def __init__(self, client: redis.Redis | None = None) -> None:
        self._client = client or redis.Redis(
            host=settings.redis_host,
            port=settings.redis_port,
            password=settings.redis_password or None,
            db=settings.redis_db,
        )

    async def reserve(self, key: str, payload_hash: str, ttl: int) -> bool:
        reservation_key = key + self._RESERVED
        result = await self._client.set(reservation_key, payload_hash, ex=ttl, nx=True)
        return bool(result)

    async def store(self, key: str, response: dict[str, Any], ttl: int) -> None:
        await self._client.set(
            key + self._RESPONSE,
            json.dumps(response),
            ex=ttl,
        )

    async def fetch(self, key: str) -> dict[str, Any] | None:
        raw = await self._client.get(key + self._RESPONSE)
        if raw is None:
            return None
        return json.loads(raw)

    async def release(self, key: str) -> None:
        await self._client.delete(key + self._RESERVED)
''')


# --- app/services/notification_service.py ---
write("services/notification_service.py", '''"""Верхнеуровневый оркестратор."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select

from app.core.config import settings
from app.core.dependencies import (
    idempotency_store,
    priority_resolver,
)
from app.db.models import Notification as NotificationModel
from app.db.models import Outbox
from app.db.session import SessionLocal
from app.domain.priority import Priority

log = logging.getLogger(__name__)


def _hash_payload(channel: str, recipient_ids: list[str], payload: dict[str, Any]) -> str:
    sorted_ids = sorted(recipient_ids)
    raw = f"{channel}|{','.join(sorted_ids)}|{json.dumps(payload, sort_keys=True)}"
    return hashlib.sha256(raw.encode()).hexdigest()


class NotificationService:
    def __init__(self) -> None:
        self._idem = idempotency_store()
        self._priority_resolver = priority_resolver()

    async def create(
        self,
        channel: str,
        priority: Priority,
        recipient_ids: list[UUID],
        payload: dict[str, Any],
        idempotency_key: str | None = None,
        scheduled_at: datetime | None = None,
    ) -> dict[str, Any]:
        recipient_strs = [str(r) for r in recipient_ids]
        payload_hash = _hash_payload(channel, recipient_strs, payload)

        if idempotency_key:
            existing = await self._idem.fetch(idempotency_key)
            if existing is not None:
                return {**existing, "idempotent_replay": True}

            reserved = await self._idem.reserve(
                idempotency_key,
                payload_hash,
                settings.notifications_idempotency_ttl,
            )
            if not reserved:
                await asyncio.sleep(0.05)
                existing = await self._idem.fetch(idempotency_key)
                if existing is not None:
                    return {**existing, "idempotent_replay": True}

        ids: list[str] = []
        async with SessionLocal() as session:
            async with session.begin():
                for rid in recipient_ids:
                    nid = uuid4()
                    now = datetime.utcnow()
                    session.add(
                        NotificationModel(
                            id=nid,
                            recipient_id=rid,
                            channel=channel,
                            priority=priority.value,
                            payload=payload,
                            idempotency_key=UUID(idempotency_key) if idempotency_key else None,
                            status="queued",
                            attempts=0,
                            scheduled_at=scheduled_at,
                            created_at=now,
                            updated_at=now,
                        )
                    )
                    session.add(
                        Outbox(
                            aggregate_id=nid,
                            event_type="notification.created",
                            payload={
                                "notification_id": str(nid),
                                "recipient_id": str(rid),
                                "channel": channel,
                                "priority": priority.value,
                                "payload": payload,
                            },
                        )
                    )
                    ids.append(str(nid))

        response = {"notification_ids": ids}
        if idempotency_key:
            await self._idem.store(
                idempotency_key, response, settings.notifications_idempotency_ttl
            )

        return {**response, "idempotent_replay": False}

    async def dispatch(self, batch_size: int = 100) -> int:
        from app.core.dependencies import broker

        async with SessionLocal() as session:
            async with session.begin():
                stmt = (
                    select(Outbox)
                    .where(Outbox.published_at.is_(None))
                    .order_by(Outbox.created_at)
                    .limit(batch_size)
                )
                rows = (await session.execute(stmt)).scalars().all()

                if not rows:
                    return 0

                b = broker()
                published = 0
                for row in rows:
                    routing_key = self._priority_resolver.routing_key_for(
                        Priority(row.payload["priority"])
                    )
                    try:
                        await b.publish(
                            routing_key,
                            row.payload,
                            headers={
                                "message_id": str(row.aggregate_id),
                                "aggregate_id": str(row.aggregate_id),
                            },
                        )
                        row.published_at = datetime.utcnow()
                        row.attempts += 1
                        published += 1
                    except Exception as e:
                        row.attempts += 1
                        row.last_error = str(e)[:1024]
                        log.exception("outbox.publish.failed id=%s", row.id)
                return published
''')


# --- app/services/priority_resolver.py ---
write("services/priority_resolver.py", '''"""Реализация PriorityResolver по умолчанию."""

from __future__ import annotations

from app.contracts.priority_resolver import PriorityResolver
from app.core.config import settings
from app.domain.priority import Priority


class DefaultPriorityResolver(PriorityResolver):
    def topic_for(self, priority: Priority) -> str:
        return f"{settings.notifications_topic_prefix}.{priority.value}"

    def routing_key_for(self, priority: Priority) -> str:
        return priority.value
''')


# --- app/services/rate_limiter.py ---
write("services/rate_limiter.py", '''"""Rate limiter поверх Redis с fixed-window стратегией."""

from __future__ import annotations

import time

import redis.asyncio as redis

from app.contracts.rate_limiter import RateLimiter
from app.core.config import settings


class RedisRateLimiter(RateLimiter):
    def __init__(self, client: redis.Redis | None = None) -> None:
        self._client = client or redis.Redis(
            host=settings.redis_host,
            port=settings.redis_port,
            password=settings.redis_password or None,
            db=settings.redis_db,
        )

    async def try_acquire(self, bucket: str, max_tokens: int, window_seconds: int) -> bool:
        window = int(time.time() // window_seconds)
        key = f"ratelimit:{bucket}:{window}"
        count = await self._client.incr(key)
        if count == 1:
            await self._client.expire(key, window_seconds)
        return count <= max_tokens
''')


# --- app/services/retry_policy.py ---
write("services/retry_policy.py", '''"""Экспоненциальный backoff с верхней границей."""

from __future__ import annotations

from app.contracts.retry_policy import RetryPolicy


class ExponentialBackoffRetryPolicy(RetryPolicy):
    def __init__(self, max_attempts: int, base_delay_ms: int, max_delay_ms: int) -> None:
        self._max_attempts = max_attempts
        self._base_delay_ms = base_delay_ms
        self._max_delay_ms = max_delay_ms

    def delay_ms(self, attempt: int) -> int:
        delay = self._base_delay_ms * (2 ** (attempt - 1))
        return min(delay, self._max_delay_ms)

    def max_attempts(self) -> int:
        return self._max_attempts

    def should_give_up(self, attempt: int) -> bool:
        return attempt > self._max_attempts
''')


# --- app/services/brokers/broker_factory.py ---
write("services/brokers/broker_factory.py", '''"""Фабрика: возвращает реализацию MessageBroker по конфигу."""

from __future__ import annotations

from app.contracts.message_broker import MessageBroker
from app.core.config import settings


class BrokerFactory:
    _registry: dict[str, type[MessageBroker]] = {}

    @classmethod
    def register(cls, name: str, broker_cls: type[MessageBroker]) -> None:
        cls._registry[name] = broker_cls

    @classmethod
    def make(cls, name: str | None = None) -> MessageBroker:
        name = name or settings.notifications_broker
        if name not in cls._registry:
            raise ValueError(f"Broker not registered: {name}")
        return cls._registry[name]()


def _register_defaults() -> None:
    from app.services.brokers.kafka_broker import KafkaBroker
    from app.services.brokers.rabbitmq_broker import RabbitMqBroker

    BrokerFactory.register("kafka", KafkaBroker)
    BrokerFactory.register("rabbitmq", RabbitMqBroker)


_register_defaults()
''')


# --- app/services/brokers/kafka_broker.py ---
write("services/brokers/kafka_broker.py", '''"""Реализация брокера Kafka поверх aiokafka."""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer

from app.contracts.message_broker import MessageBroker, MessageEnvelope
from app.core.config import settings

log = logging.getLogger(__name__)


class KafkaBroker(MessageBroker):
    def __init__(self) -> None:
        self._producer: AIOKafkaProducer | None = None
        self._consumer: AIOKafkaConsumer | None = None
        self._prefix = settings.notifications_topic_prefix

    async def _producer_conn(self) -> AIOKafkaProducer:
        if self._producer is None:
            self._producer = AIOKafkaProducer(
                bootstrap_servers=settings.kafka_brokers_list,
                client_id=settings.kafka_client_id,
                enable_idempotence=True,
                acks="all",
                value_serializer=lambda v: json.dumps(v).encode("utf-8"),
            )
            await self._producer.start()
        return self._producer

    async def publish(
        self,
        topic: str,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> None:
        full_topic = f"{self._prefix}.{topic}"
        headers_with_trace = {
            "trace_id": (headers or {}).get("trace_id", str(uuid.uuid4())),
            "published_at": datetime.now(UTC).isoformat(),
            **(headers or {}),
        }
        producer = await self._producer_conn()
        await producer.send_and_wait(
            full_topic,
            value={"payload": payload},
            headers=[(k, v.encode()) for k, v in headers_with_trace.items()],
        )
        log.debug("broker.published broker=kafka topic=%s", full_topic)

    async def consume(
        self,
        topics: list[str],
        handler: Callable[[MessageEnvelope, MessageBroker, str], None],
    ) -> None:
        full_topics = [f"{self._prefix}.{t}" for t in topics]
        self._consumer = AIOKafkaConsumer(
            *full_topics,
            bootstrap_servers=settings.kafka_brokers_list,
            group_id=settings.kafka_consumer_group,
            client_id=settings.kafka_client_id,
            enable_auto_commit=False,
            auto_offset_reset="earliest",
        )
        await self._consumer.start()
        try:
            async for msg in self._consumer:
                headers = {k: v.decode() for k, v in (msg.headers or [])}
                message_id = msg.key.decode() if msg.key else headers.get("message_id", uuid.uuid4().hex)
                body = json.loads(msg.value) if msg.value else {}
                payload = body.get("payload", body)
                envelope = MessageEnvelope(
                    broker="kafka",
                    topic=msg.topic,
                    message_id=str(message_id),
                    headers=headers,
                    payload=payload,
                    raw=msg,
                )
                handler(envelope, self, msg.topic)
                await self._consumer.commit()
        finally:
            await self._consumer.stop()

    async def ack(self, topic: str, message_id: str) -> None:
        return

    async def nack(self, topic: str, message_id: str, requeue: bool = False) -> None:
        return
''')


# --- app/services/brokers/rabbitmq_broker.py ---
write("services/brokers/rabbitmq_broker.py", '''"""Реализация брокера RabbitMQ поверх aio-pika."""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import aio_pika
from aio_pika import DeliveryMode, ExchangeType, Message
from aio_pika.abc import AbstractRobustChannel, AbstractRobustConnection

from app.contracts.message_broker import MessageBroker, MessageEnvelope
from app.core.config import settings

log = logging.getLogger(__name__)


class RabbitMqBroker(MessageBroker):
    def __init__(self) -> None:
        self._connection: AbstractRobustConnection | None = None
        self._channel: AbstractRobustChannel | None = None
        self._exchange: aio_pika.abc.AbstractRobustExchange | None = None

    async def _connect(self) -> AbstractRobustChannel:
        if self._channel is not None:
            return self._channel
        self._connection = await aio_pika.connect_robust(
            host=settings.rabbitmq_host,
            port=settings.rabbitmq_port,
            login=settings.rabbitmq_user,
            password=settings.rabbitmq_password,
            virtualhost=settings.rabbitmq_vhost,
        )
        self._channel = await self._connection.channel(publisher_confirms=True)
        await self._channel.set_qos(prefetch_count=10)
        self._exchange = await self._channel.declare_exchange(
            settings.rabbitmq_exchange,
            ExchangeType.TOPIC,
            durable=True,
        )
        return self._channel

    async def publish(
        self,
        topic: str,
        payload: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> None:
        await self._connect()
        assert self._exchange is not None
        message = Message(
            body=json.dumps(payload).encode("utf-8"),
            content_type="application/json",
            delivery_mode=DeliveryMode.PERSISTENT,
            message_id=(headers or {}).get("message_id", str(uuid.uuid4())),
            headers={
                "trace_id": (headers or {}).get("trace_id", str(uuid.uuid4())),
                "published_at": datetime.now(UTC).isoformat(),
                **(headers or {}),
            },
        )
        await self._exchange.publish(message, routing_key=topic)
        log.debug("broker.published broker=rabbitmq routing_key=%s", topic)

    async def consume(
        self,
        topics: list[str],
        handler: Callable[[MessageEnvelope, MessageBroker, str], None],
    ) -> None:
        channel = await self._connect()
        await channel.declare_exchange(settings.rabbitmq_dlx, ExchangeType.TOPIC, durable=True)
        for topic in topics:
            queue = await channel.declare_queue(
                f"notifications.{topic}",
                durable=True,
                arguments={
                    "x-dead-letter-exchange": settings.rabbitmq_dlx,
                    "x-dead-letter-routing-key": topic,
                    "x-max-priority": 10,
                },
            )
            dlq = await channel.declare_queue(
                f"notifications.{topic}.dlq",
                durable=True,
            )
            await queue.bind(self._exchange, routing_key=topic)
            dlx_exchange = await channel.get_exchange(settings.rabbitmq_dlx)
            await dlq.bind(dlx_exchange, routing_key=topic)
            await queue.consume(self._make_callback(handler, topic))

    def _make_callback(
        self,
        handler: Callable[[MessageEnvelope, MessageBroker, str], None],
        topic: str,
    ) -> Callable[[Any], Any]:
        def _cb(message: aio_pika.abc.AbstractIncomingMessage) -> None:
            async with message.process(requeue=False):
                payload = json.loads(message.body)
                envelope = MessageEnvelope(
                    broker="rabbitmq",
                    topic=topic,
                    message_id=message.message_id or str(uuid.uuid4()),
                    headers={k: str(v) for k, v in (message.headers or {}).items()},
                    payload=payload,
                    raw=message,
                )
                handler(envelope, self, topic)

        return _cb

    async def ack(self, topic: str, message_id: str) -> None:
        return

    async def nack(self, topic: str, message_id: str, requeue: bool = False) -> None:
        return
''')
