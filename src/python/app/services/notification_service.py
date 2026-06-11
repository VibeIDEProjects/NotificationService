"""Верхнеуровневый оркестратор."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import or_, select

from app.core.config import settings
from app.core.dependencies import (
    idempotency_store,
    priority_resolver,
)
from app.db.models import Notification as NotificationModel
from app.db.models import NotificationStatusHistory
from app.db.models import Outbox
from app.db.session import SessionLocal
from app.observability import metrics as obs
from app.domain.priority import Priority
from app.domain.status import Status

log = logging.getLogger(__name__)


def _hash_payload(channel: str, recipient_ids: list[str], payload: dict[str, Any]) -> str:
    sorted_ids = sorted(recipient_ids)
    raw = f"{channel}|{','.join(sorted_ids)}|{json.dumps(payload, sort_keys=True)}"
    return hashlib.sha256(raw.encode()).hexdigest()


def _utcnow() -> datetime:
    """Timezone-aware UTC now. Used for `scheduled_at` comparisons."""
    return datetime.now(timezone.utc)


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
        # IT-5: рендерим Jinja-шаблон если включено. До idempotency
        # check, чтобы dedup ловил одинаковые шаблоны+контексты.
        if settings.notifications_templates_enabled:
            payload = render_payload(payload)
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
                    now = datetime.now(timezone.utc)
                    obs.record_created(channel=channel, priority=priority.value, replay=False)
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
        """Опубликовать батч outbox-строк в брокер.

        D-4: пропускать строки, у которых notification имеет будущий
        ``scheduled_at``. NULL ``scheduled_at`` считается «публиковать
        сразу».
        """
        from app.core.dependencies import broker

        now = _utcnow()
        async with SessionLocal() as session:
            async with session.begin():
                # JOIN with notifications so we can filter on scheduled_at.
                # The outbox is the source of truth for *what* to publish;
                # the notification is the source of truth for *when*.
                # IT-8: пропускаем cancelled-уведомления — их outbox-строка
                # остаётся (для аудита), но публиковать нечего.
                stmt = (
                    select(Outbox, NotificationModel.scheduled_at)
                    .join(
                        NotificationModel,
                        Outbox.aggregate_id == NotificationModel.id,
                    )
                    .where(Outbox.published_at.is_(None))
                    .where(NotificationModel.status != Status.CANCELLED.value)
                    .where(
                        or_(
                            NotificationModel.scheduled_at.is_(None),
                            NotificationModel.scheduled_at <= now,
                        )
                    )
                    .order_by(Outbox.created_at)
                    .limit(batch_size)
                )
                rows = (await session.execute(stmt)).all()

                if not rows:
                    return 0

                b = broker()
                published = 0
                for row, _scheduled in rows:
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
                        row.published_at = datetime.now(timezone.utc)
                        row.attempts += 1
                        published += 1
                        obs.record_outbox_published(priority=row.payload["priority"], ok=True)
                    except Exception as e:
                        row.attempts += 1
                        row.last_error = str(e)[:1024]
                        log.exception("outbox.publish.failed id=%s", row.id)
                        obs.record_outbox_published(priority=row.payload["priority"], ok=False)
                return published

    async def due_scheduled_count(self) -> int:
        """Сколько notification'ов имеют ``scheduled_at <= now()``, но их
        outbox-строка ещё не опубликована. Используется тиком scheduled
        publisher'а для observability и тестов.
        """
        now = _utcnow()
        async with SessionLocal() as session:
            stmt = (
                select(Outbox.id)
                .join(NotificationModel, Outbox.aggregate_id == NotificationModel.id)
                .where(Outbox.published_at.is_(None))
                .where(NotificationModel.scheduled_at.is_not(None))
                .where(NotificationModel.scheduled_at <= now)
            )
            return len((await session.execute(stmt)).all())

    async def cancel(self, notification_id: UUID) -> dict[str, Any]:
        """Отменить запланированное уведомление (IT-8).

        Возвращает dict с ``status`` (``"cancelled"`` или
        ``"noop"`` для идемпотентного повтора) и ``previous_status``.

        Правила:
          - ``status='queued'`` -> ``status='cancelled'``, ``cancelled_at=now``.
            Outbox-строка остаётся (с ``published_at IS NULL``) и
            ``dispatch()`` её просто пропустит по фильтру.
          - ``status='cancelled'`` (повтор) -> noop, возвращаем 200.
          - Любой другой (``sent``, ``delivered``, ``failed``) -> 409,
            поднимаем ``ValueError``.
        """
        from fastapi import HTTPException  # local import чтобы не циркуляр

        now = _utcnow()
        async with SessionLocal() as session:
            async with session.begin():
                row = (
                    await session.execute(
                        select(NotificationModel)
                        .where(NotificationModel.id == notification_id)
                        .with_for_update()
                    )
                ).scalar_one_or_none()
                if row is None:
                    raise HTTPException(status_code=404, detail={"error": "not_found"})
                if row.status == Status.CANCELLED.value:
                    return {"status": "noop", "previous_status": Status.CANCELLED.value}
                if row.status != Status.QUEUED.value:
                    raise HTTPException(
                        status_code=409,
                        detail={
                            "error": "invalid_state_transition",
                            "current_status": row.status,
                            "required_status": Status.QUEUED.value,
                            "reason": "cancel only allowed from queued",
                        },
                    )
                previous = row.status
                row.status = Status.CANCELLED.value
                row.cancelled_at = now
                row.updated_at = now
                session.add(
                    NotificationStatusHistory(
                        notification_id=row.id,
                        from_status=previous,
                        to_status=Status.CANCELLED.value,
                        meta={"actor": "api", "reason": "user_cancelled"},
                    )
                )
            await session.refresh(row)
            obs.record_status_change(channel=row.channel, to_status=Status.CANCELLED.value)
            log.info("notification.cancelled notification_id=%s", str(row.id))
        return {"status": "cancelled", "previous_status": previous}
