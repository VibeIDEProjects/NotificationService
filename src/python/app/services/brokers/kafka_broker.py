"""Реализация MessageBroker поверх aiokafka."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer

from app.contracts.message_broker import BrokerHandler, MessageBroker, MessageEnvelope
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
        handler: BrokerHandler,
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
                await handler(envelope, self, msg.topic)
                await self._consumer.commit()
        finally:
            await self._consumer.stop()

    async def ack(self, topic: str, message_id: str) -> None:
        return

    async def nack(self, topic: str, message_id: str, requeue: bool = False) -> None:
        return
