"""Сквозной smoke-тест NotificationService.

Сценарий:
    NotificationService.create()
        -> INSERT notifications (status="queued")
        -> INSERT outbox
    NotificationService.dispatch()
        -> SELECT unpublished outbox -> broker.publish()
    NotificationConsumer._handle(envelope, broker, topic)
        -> SELECT notification -> channel.send() -> status="sent"
        -> INSERT notification_status_history

Зеркалит tests/Integration/NotificationFlowTest.php в Laravel-стеке.

Фикстуры берутся из tests/conftest.py: ``engine`` создаёт таблицы и
перепривязывает SessionLocal, ``seed_recipient`` очищает БД и вставляет
тестового Recipient, ``in_memory_broker`` / ``in_memory_idempotency``
подменяют реальные Kafka / Redis, ``configured_sms_channel`` ставит
канал с mock-провайдером без ошибок.
"""

from __future__ import annotations

import uuid

import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts.message_broker import MessageEnvelope
from app.db.models import Notification, NotificationStatusHistory, Outbox
from app.domain.priority import Priority
from app.domain.status import Status
from app.services.notification_service import NotificationService
from app.workers.notification_consumer import NotificationConsumer

from tests.support.in_memory_broker import InMemoryBroker

RECIPIENT_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")


async def test_create_creates_queued_notifications_and_outbox_rows(
    seed_recipient: None,
    in_memory_broker: InMemoryBroker,
    session: AsyncSession,
) -> None:
    service = NotificationService()
    result = await service.create(
        channel="sms",
        priority=Priority.TRANSACTIONAL,
        recipient_ids=[RECIPIENT_ID],
        payload={"text": "hello"},
    )

    assert "notification_ids" in result
    assert result["idempotent_replay"] is False
    assert len(result["notification_ids"]) == 1
    notification_id = uuid.UUID(result["notification_ids"][0])

    n = (
        await session.execute(
            select(Notification).where(Notification.id == notification_id)
        )
    ).scalar_one()
    assert n.status == Status.QUEUED.value
    assert n.channel == "sms"
    assert n.priority == Priority.TRANSACTIONAL.value
    assert n.payload == {"text": "hello"}

    outbox_rows = (await session.execute(select(Outbox))).scalars().all()
    assert len(outbox_rows) == 1
    assert outbox_rows[0].aggregate_id == notification_id
    assert outbox_rows[0].event_type == "notification.created"
    assert outbox_rows[0].published_at is None


async def test_full_flow_create_to_sent(
    seed_recipient: None,
    in_memory_broker: InMemoryBroker,
    configured_sms_channel: object,
    session: AsyncSession,
) -> None:
    """Полный путь: create -> dispatch (publish) -> consumer -> status="sent"."""
    service = NotificationService()
    result = await service.create(
        channel="email",
        priority=Priority.MARKETING,
        recipient_ids=[RECIPIENT_ID],
        payload={"subject": "Hello there"},
    )
    notification_id = uuid.UUID(result["notification_ids"][0])

    # dispatch: outbox -> broker.publish
    published = await service.dispatch()
    assert published == 1

    # InMemoryBroker.messages — список dict с topic/payload/headers/message_id
    messages = in_memory_broker.messages
    assert len(messages) == 1
    msg = messages[0]
    assert msg["topic"] == Priority.MARKETING.value
    assert msg["payload"]["notification_id"] == str(notification_id)
    assert msg["headers"]["message_id"] == str(notification_id)

    # outbox-строка помечена как опубликованная
    outbox_row = (
        await session.execute(
            select(Outbox).where(Outbox.aggregate_id == notification_id)
        )
    ).scalar_one()
    assert outbox_row.published_at is not None
    assert outbox_row.attempts == 1

    # Эмулируем работу consumer'а: прямой вызов хендлера с тем же envelope,
    # что и в PHP-тесте (см. NotificationFlowTest::test_full_flow_create_to_sent).
    envelope = MessageEnvelope(
        broker="in-memory",
        topic=msg["topic"],
        message_id=msg["message_id"],
        headers=msg["headers"],
        payload=msg["payload"],
        raw=None,
    )
    consumer = NotificationConsumer()
    await consumer._handle(envelope, in_memory_broker, msg["topic"])

    # Проверяем итоговое состояние
    n = (
        await session.execute(
            select(Notification).where(Notification.id == notification_id)
        )
    ).scalar_one()
    assert n.status == Status.SENT.value
    assert n.attempts == 1
    # provider подставлен из configured_sms_channel -> MockSmsProvider
    assert n.provider == "mock_sms"
    assert n.provider_message_id is not None
    assert n.provider_message_id.startswith("mock_sms_")
    assert n.sent_at is not None

    history = (
        await session.execute(
            select(NotificationStatusHistory).where(
                NotificationStatusHistory.notification_id == notification_id
            )
        )
    ).scalars().all()
    # Как минимум один переход: queued -> sent
    assert any(h.to_status == Status.SENT.value for h in history)


async def test_create_is_idempotent_with_same_key(
    seed_recipient: None,
    in_memory_broker: InMemoryBroker,
    in_memory_idempotency: object,
    session: AsyncSession,
) -> None:
    """Один и тот же idempotency_key даёт тот же набор notification_ids."""
    service = NotificationService()
    idem = "11111111-2222-3333-4444-555555555555"
    r1 = await service.create(
        channel="sms",
        priority=Priority.TRANSACTIONAL,
        recipient_ids=[RECIPIENT_ID],
        payload={"text": "idempotent"},
        idempotency_key=idem,
    )
    r2 = await service.create(
        channel="sms",
        priority=Priority.TRANSACTIONAL,
        recipient_ids=[RECIPIENT_ID],
        payload={"text": "idempotent"},
        idempotency_key=idem,
    )
    assert r1["notification_ids"] == r2["notification_ids"]
    assert r1["idempotent_replay"] is False
    assert r2["idempotent_replay"] is True

    # В БД появился только один Notification (а не два)
    notif_count = (await session.execute(select(Notification))).scalars().all()
    assert len(notif_count) == 1

async def test_cancel_scheduled_notification(
    seed_recipient: None,
    in_memory_broker: InMemoryBroker,
    in_memory_idempotency: object,
    session: AsyncSession,
) -> None:
    """IT-8: отмена scheduled-уведомления переводит в cancelled; повтор — noop."""
    from datetime import datetime, timedelta, timezone
    service = NotificationService()
    far_future = datetime.now(timezone.utc) + timedelta(hours=24)

    # Создаём scheduled-уведомление
    result = await service.create(
        channel="sms",
        priority=Priority.MARKETING,
        recipient_ids=[RECIPIENT_ID],
        payload={"text": "will be cancelled"},
        scheduled_at=far_future,
    )
    notification_id = uuid.UUID(result["notification_ids"][0])

    # sanity: queued, scheduled_at в будущем
    n = (
        await session.execute(
            select(Notification).where(Notification.id == notification_id)
        )
    ).scalar_one()
    assert n.status == Status.QUEUED.value
    assert n.cancelled_at is None

    # Первая отмена
    r1 = await service.cancel(notification_id)
    assert r1['status'] == 'cancelled'
    assert r1['previous_status'] == Status.QUEUED.value

    # IT-8: cancel() пишет в свой SessionLocal(); тестовая session
    # имеет свой identity map. expire_all() заставит следующий запрос
    # подтянуть свежее состояние из БД.
    session.expire_all()

    # В БД: status=cancelled, cancelled_at выставлен
    n = (
        await session.execute(
            select(Notification).where(Notification.id == notification_id)
        )
    ).scalar_one()
    assert n.status == Status.CANCELLED.value
    assert n.cancelled_at is not None

    # dispatch() не публикует cancelled-строки
    published = await service.dispatch()
    assert published == 0
    assert len(in_memory_broker.messages) == 0

    # Повторная отмена — noop
    r2 = await service.cancel(notification_id)
    assert r2["status"] == "noop"
    assert r2["previous_status"] == Status.CANCELLED.value


async def test_cancel_rejects_already_sent(
    seed_recipient: None,
    in_memory_broker: InMemoryBroker,
    configured_sms_channel: object,
    session: AsyncSession,
) -> None:
    """IT-8: 409 при попытке отменить sent-уведомление."""
    from fastapi import HTTPException
    service = NotificationService()
    result = await service.create(
        channel="email",
        priority=Priority.TRANSACTIONAL,
        recipient_ids=[RECIPIENT_ID],
        payload={"text": "doomed"},
    )
    notification_id = uuid.UUID(result["notification_ids"][0])

    # Прогоняем полный flow до sent
    await service.dispatch()
    msg = in_memory_broker.messages[0]
    envelope = MessageEnvelope(
        broker="in-memory",
        topic=msg["topic"],
        message_id=msg["message_id"],
        headers=msg["headers"],
        payload=msg["payload"],
        raw=None,
    )
    consumer = NotificationConsumer()
    await consumer._handle(envelope, in_memory_broker, msg["topic"])

    # Теперь status=sent; cancel() должен бросить 409
    try:
        await service.cancel(notification_id)
    except HTTPException as e:
        assert e.status_code == 409
        assert e.detail["error"] == "invalid_state_transition"
    else:
        raise AssertionError("expected HTTPException 409")
