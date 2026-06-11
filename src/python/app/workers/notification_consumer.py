"""Долгоживущий consumer уведомлений: читает из брокера, вызывает
channel.send(), обновляет статус, ретраит или отправляет в DLQ.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts.message_broker import BrokerHandler, MessageBroker, MessageEnvelope
from app.core.config import settings
from app.core.dependencies import broker, retry_policy
from app.db.models import Notification as NotificationModel
from app.db.models import NotificationStatusHistory
from app.db.session import SessionLocal
from app.domain.notification import Notification
from app.domain.priority import Priority
from app.domain.status import Status
from app.observability import metrics as obs
from app.services.channels.channel_registry import ChannelRegistry

log = logging.getLogger(__name__)

# Postgres SQLSTATE для unique_violation. Используется чтобы распознать
# конкретно D-2 dedup-constraint (uq_notifications_channel_provider_message_id),
# а не произвольный IntegrityError.
_PG_UNIQUE_VIOLATION = "23505"


class NotificationConsumer:
    def __init__(self) -> None:
        self._retry = retry_policy()

    async def run(self, priority_filter: str | None = None) -> None:
        b = broker()
        topics = (
            [priority_filter] if priority_filter else ["transactional", "critical", "marketing"]
        )
        await b.consume(topics, self._handle)

    async def _handle(
        self,
        envelope: MessageEnvelope,
        b: MessageBroker,
        topic: str,
    ) -> None:
        """Обработать одно сообщение.

        Outcomes:
          - Строка не найдена / уже терминальный статус -> ``ack``
            (делать нечего).
          - Провайдер ответил успехом -> commit, затем ``ack``.
          - Провайдер ответил ошибкой + ретраи исчерпаны -> commit,
            затем публикация в ``dlq`` и ``ack``.
          - Провайдер ответил ошибкой + остались ретраи -> commit,
            sleep, ``nack``.
          - D-2 dedup violation (unique index на
            (channel, provider_message_id)) -> каноничная строка уже
            существует; ``ack`` и пропуск.
        """
        payload = envelope.payload
        notification_id = payload.get("notification_id", envelope.message_id)

        outcome: str = "missing"  # одно из: missing|terminal|dedup|acked|dlq|retry
        attempts: int = 0
        last_error: str | None = None
        row: NotificationModel | None = None

        try:
            async with SessionLocal() as session:
                async with session.begin():
                    stmt = (
                        select(NotificationModel)
                        .where(NotificationModel.id == notification_id)
                        .with_for_update()
                    )
                    row = (await session.execute(stmt)).scalar_one_or_none()
                    if row is None:
                        outcome = "missing"
                        return
                    if row.status in (
                        Status.DELIVERED.value,
                        Status.FAILED.value,
                        Status.CANCELLED.value,
                    ):
                        # IT-8: cancelled — терминальное состояние.
                        # Подтверждаем и пропускаем; переотправлять нельзя.
                        outcome = "terminal"
                        return

                    attempts = (row.attempts or 0) + 1
                    row.attempts = attempts

                    channel = ChannelRegistry.get(row.channel)
                    notification = Notification(
                        id=row.id,
                        recipient_id=row.recipient_id,
                        channel=row.channel,
                        priority=Priority(row.priority),
                        payload=row.payload,
                        idempotency_key=row.idempotency_key,
                        status=Status(row.status),
                        attempts=attempts,
                    )
                    with obs.time_provider_send(
                        channel=row.channel, provider=type(channel).__name__
                    ):
                        result = await channel.send(notification)

                    if result.success:
                        row.status = Status.SENT.value
                        row.provider = result.provider_name
                        row.provider_message_id = result.provider_message_id
                        row.sent_at = datetime.now(timezone.utc)
                        row.updated_at = datetime.now(timezone.utc)
                        self._log_status(
                            session,
                            str(row.id),
                            None,
                            Status.SENT.value,
                            {"provider": result.provider_name},
                        )
                        obs.record_sent(channel=row.channel, provider=result.provider_name)
                        outcome = "acked"
                    elif self._retry.should_give_up(attempts):
                        row.status = Status.FAILED.value
                        row.last_error = result.error
                        row.updated_at = datetime.now(timezone.utc)
                        self._log_status(
                            session,
                            str(row.id),
                            None,
                            Status.FAILED.value,
                            {"error": result.error},
                        )
                        obs.record_failed(
                            channel=row.channel,
                            provider=result.provider_name,
                            reason="gave_up",
                        )
                        last_error = result.error
                        outcome = "dlq"
                    else:
                        row.last_error = result.error
                        row.updated_at = datetime.now(timezone.utc)
                        outcome = "retry"
        except IntegrityError as exc:
            # D-2: unique partial index на (channel, provider_message_id).
            # Каноничная строка уже имеет этот provider_message_id;
            # текущее сообщение — дубль по бизнес-определению.
            # Ack и пропускаем.
            orig = getattr(exc, "orig", None)
            sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
            if sqlstate == _PG_UNIQUE_VIOLATION:
                channel_label = row.channel if row is not None else "unknown"
                obs.record_dedup(channel=channel_label)
                log.warning(
                    "notification.duplicate_provider_message_id "
                    "notification_id=%s",
                    notification_id,
                )
                outcome = "dedup"
            else:
                raise

        # Действия с брокером после транзакции.
        if outcome in ("missing", "terminal", "acked", "dedup"):
            await b.ack(topic, envelope.message_id)
        elif outcome == "dlq":
            await b.publish(
                "dlq",
                payload,
                headers={
                    "message_id": envelope.message_id,
                    "final_error": last_error or "",
                },
            )
            await b.ack(topic, envelope.message_id)
        else:  # retry
            await asyncio.sleep(self._retry.delay_ms(attempts) / 1000.0)
            await b.nack(topic, envelope.message_id, requeue=True)

    @staticmethod
    def _log_status(
        session: AsyncSession,
        notification_id: str,
        from_status: str | None,
        to_status: str,
        meta: dict,
    ) -> None:
        session.add(
            NotificationStatusHistory(
                notification_id=UUID(notification_id),
                from_status=from_status,
                to_status=to_status,
                meta=meta,
            )
        )
        log.info(
            "notification.status_changed notification_id=%s from=%s to=%s",
            notification_id,
            from_status,
            to_status,
        )


# `BrokerHandler` импортирован выше только ради typing alias.
_ = BrokerHandler


async def main() -> None:
    logging.basicConfig(level=settings.log_level.upper(), format="%(message)s")
    consumer = NotificationConsumer()
    await consumer.run()


if __name__ == "__main__":
    asyncio.run(main())
