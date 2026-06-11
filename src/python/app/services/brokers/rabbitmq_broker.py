"""Реализация MessageBroker поверх aio-pika."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

import aio_pika
from aio_pika import DeliveryMode, ExchangeType, Message
from aio_pika.abc import (
    AbstractIncomingMessage,
    AbstractRobustChannel,
    AbstractRobustConnection,
    AbstractRobustExchange,
)

from app.contracts.message_broker import BrokerHandler, MessageBroker, MessageEnvelope
from app.core.config import settings

log = logging.getLogger(__name__)


class RabbitMqBroker(MessageBroker):
    def __init__(self) -> None:
        self._connection: AbstractRobustConnection | None = None
        self._channel: AbstractRobustChannel | None = None
        self._exchange: AbstractRobustExchange | None = None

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
        handler: BrokerHandler,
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
        handler: BrokerHandler,
        topic: str,
    ):
        async def _cb(message: AbstractIncomingMessage) -> None:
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
                await handler(envelope, self, topic)

        return _cb

    async def ack(self, topic: str, message_id: str) -> None:
        return

    async def nack(self, topic: str, message_id: str, requeue: bool = False) -> None:
        return
