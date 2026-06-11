"""Перевод комментариев: workers/ + api/. Партия 4a."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "python" / "app"


def write(rel: str, content: str) -> None:
    p = SRC / rel
    p.write_text(content, encoding="utf-8")
    print(f"OK: {p.relative_to(ROOT)} ({p.stat().st_size} B)")


# --- app/workers/notification_consumer.py ---
write("workers/notification_consumer.py", '''"""Долгоживущий consumer уведомлений."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.contracts.message_broker import MessageBroker, MessageEnvelope
from app.core.config import settings
from app.core.dependencies import broker, retry_policy
from app.db.models import Notification as NotificationModel
from app.db.models import NotificationStatusHistory
from app.db.session import SessionLocal
from app.domain.notification import Notification
from app.domain.priority import Priority
from app.domain.status import Status
from app.services.channels.channel_registry import ChannelRegistry

log = logging.getLogger(__name__)


class NotificationConsumer:
    def __init__(self) -> None:
        self._retry = retry_policy()

    async def run(self, priority_filter: str | None = None) -> None:
        b = broker()
        topics = [priority_filter] if priority_filter else ["transactional", "critical", "marketing"]
        await b.consume(topics, self._handle)

    async def _handle(
        self,
        envelope: MessageEnvelope,
        b: MessageBroker,
        topic: str,
    ) -> None:
        payload = envelope.payload
        notification_id = payload.get("notification_id", envelope.message_id)

        async with SessionLocal() as session:
            async with session.begin():
                stmt = (
                    select(NotificationModel)
                    .where(NotificationModel.id == notification_id)
                    .with_for_update()
                )
                row = (await session.execute(stmt)).scalar_one_or_none()
                if row is None:
                    await b.ack(topic, envelope.message_id)
                    return
                if row.status in (Status.DELIVERED.value, Status.FAILED.value):
                    await b.ack(topic, envelope.message_id)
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
                result = channel.send(notification)

                if result.success:
                    row.status = Status.SENT.value
                    row.provider = result.provider_name
                    row.provider_message_id = result.provider_message_id
                    row.sent_at = datetime.utcnow()
                    row.updated_at = datetime.utcnow()
                    self._log_status(session, str(row.id), None, Status.SENT.value, {"provider": result.provider_name})
                    await b.ack(topic, envelope.message_id)
                else:
                    if self._retry.should_give_up(attempts):
                        row.status = Status.FAILED.value
                        row.last_error = result.error
                        row.updated_at = datetime.utcnow()
                        self._log_status(
                            session, str(row.id), None, Status.FAILED.value, {"error": result.error}
                        )
                        await b.publish(
                            "dlq",
                            payload,
                            headers={"message_id": envelope.message_id, "final_error": result.error or ""},
                        )
                        await b.ack(topic, envelope.message_id)
                    else:
                        row.last_error = result.error
                        row.updated_at = datetime.utcnow()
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


async def main() -> None:
    logging.basicConfig(level=settings.log_level.upper(), format="%(message)s")
    consumer = NotificationConsumer()
    await consumer.run()


if __name__ == "__main__":
    asyncio.run(main())
''')


# --- app/workers/outbox_publisher.py ---
write("workers/outbox_publisher.py", '''"""Долгоживущий outbox-публишер."""

from __future__ import annotations

import asyncio
import logging

from app.core.config import settings
from app.services.notification_service import NotificationService

log = logging.getLogger(__name__)


async def main() -> None:
    logging.basicConfig(level=settings.log_level.upper(), format="%(message)s")
    service = NotificationService()
    while True:
        try:
            n = await service.dispatch(batch_size=100)
            if n > 0:
                log.info("outbox.published count=%d", n)
        except Exception:
            log.exception("outbox.publisher.error")
        await asyncio.sleep(0.5)


if __name__ == "__main__":
    asyncio.run(main())
''')


# --- app/api/health.py ---
write("api/health.py", '''"""Health-эндпоинты."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter
from fastapi.responses import ORJSONResponse
from sqlalchemy import text

from app.db.session import engine

router = APIRouter(tags=["health"])


@router.get("/health/live")
async def live() -> dict[str, Any]:
    return {"status": "ok", "checks": []}


@router.get("/health/ready")
async def ready() -> ORJSONResponse:
    checks: dict[str, Any] = {}
    start = time.perf_counter()
    try:
        async with engine.begin() as conn:
            await conn.execute(text("SELECT 1"))
        checks["postgres"] = {"ok": True, "latency_ms": round((time.perf_counter() - start) * 1000, 2)}
    except Exception as e:
        checks["postgres"] = {"ok": False, "error": str(e)}
    all_ok = all(c.get("ok") for c in checks.values())
    return ORJSONResponse(
        content={"status": "ok" if all_ok else "down", "checks": checks},
        status_code=200 if all_ok else 503,
    )
''')


# --- app/api/middleware.py ---
write("api/middleware.py", '''"""Middleware: проброс trace_id, валидация Idempotency-Key."""

from __future__ import annotations

import uuid
from typing import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import ORJSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import settings


class TraceAndIdempotencyMiddleware(BaseHTTPMiddleware):
    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        trace_id = request.headers.get("X-Trace-Id") or str(uuid.uuid4())
        request.state.trace_id = trace_id

        key = request.headers.get("Idempotency-Key")
        if key is not None:
            try:
                UUID(key)
            except ValueError:
                return ORJSONResponse(
                    {
                        "error": "invalid_idempotency_key",
                        "message": "Idempotency-Key must be a valid UUID",
                        "trace_id": trace_id,
                    },
                    status_code=400,
                )
        request.state.idempotency_key = key

        response = await call_next(request)
        response.headers["X-Trace-Id"] = trace_id
        return response
''')


# --- app/api/v1/notifications.py ---
write("api/v1/notifications.py", '''"""POST/GET /api/v1/notifications."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, field_validator

from app.core.config import settings
from app.db.models import Notification as NotificationModel
from app.db.session import SessionLocal
from app.domain.priority import Priority
from app.domain.status import Status
from app.services.notification_service import NotificationService

router = APIRouter(prefix="/notifications", tags=["notifications"])


class CreateNotificationRequest(BaseModel):
    channel: str
    priority: str
    recipients: list[UUID] = Field(min_length=1, max_length=10000)
    payload: dict[str, Any]
    scheduled_at: datetime | None = None

    @field_validator("channel")
    @classmethod
    def _check_channel(cls, v: str) -> str:
        if v not in settings.channel_list:
            raise ValueError(f"channel must be one of {settings.channel_list}")
        return v

    @field_validator("priority")
    @classmethod
    def _check_priority(cls, v: str) -> str:
        if v not in {p.value for p in Priority}:
            raise ValueError(f"priority must be one of {[p.value for p in Priority]}")
        return v


class CreateNotificationResponse(BaseModel):
    notification_ids: list[str]
    status: str
    trace_id: str
    idempotent_replay: bool


@router.post("", status_code=202, response_model=CreateNotificationResponse)
async def create_notification(body: CreateNotificationRequest, request: Request) -> CreateNotificationResponse:
    service = NotificationService()
    result = await service.create(
        channel=body.channel,
        priority=Priority(body.priority),
        recipient_ids=body.recipients,
        payload=body.payload,
        idempotency_key=request.state.idempotency_key,
        scheduled_at=body.scheduled_at,
    )
    return CreateNotificationResponse(
        notification_ids=result["notification_ids"],
        status=Status.QUEUED.value,
        trace_id=request.state.trace_id,
        idempotent_replay=result.get("idempotent_replay", False),
    )


@router.get("/{notification_id}")
async def get_notification(notification_id: UUID) -> dict[str, Any]:
    async with SessionLocal() as session:
        row = await session.get(NotificationModel, notification_id)
        if row is None:
            raise HTTPException(status_code=404, detail={"error": "not_found"})
        return _to_dto(row)


def _to_dto(row: NotificationModel) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "recipient_id": str(row.recipient_id) if row.recipient_id else None,
        "channel": row.channel,
        "priority": row.priority,
        "payload": row.payload,
        "idempotency_key": str(row.idempotency_key) if row.idempotency_key else None,
        "status": row.status,
        "provider": row.provider,
        "attempts": row.attempts,
        "last_error": row.last_error,
        "provider_message_id": row.provider_message_id,
        "scheduled_at": row.scheduled_at.isoformat() if row.scheduled_at else None,
        "sent_at": row.sent_at.isoformat() if row.sent_at else None,
        "delivered_at": row.delivered_at.isoformat() if row.delivered_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
''')


# --- app/api/v1/recipients.py ---
write("api/v1/recipients.py", '''"""GET /api/v1/recipients/{id}/notifications."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app.db.models import Notification as NotificationModel
from app.db.session import SessionLocal

router = APIRouter(prefix="/recipients", tags=["recipients"])


@router.get("/{recipient_id}/notifications")
async def get_recipient_notifications(
    recipient_id: UUID,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    status: str | None = Query(None),
    channel: str | None = Query(None),
    priority: str | None = Query(None),
) -> dict[str, Any]:
    async with SessionLocal() as session:
        base = select(NotificationModel).where(NotificationModel.recipient_id == recipient_id)
        if status:
            base = base.where(NotificationModel.status == status)
        if channel:
            base = base.where(NotificationModel.channel == channel)
        if priority:
            base = base.where(NotificationModel.priority == priority)

        total_stmt = select(func.count()).select_from(base.subquery())
        total = (await session.execute(total_stmt)).scalar_one()

        rows = (
            (
                await session.execute(
                    base.order_by(NotificationModel.created_at.desc()).limit(limit).offset(offset)
                )
            )
            .scalars()
            .all()
        )

        items = [
            {
                "id": str(r.id),
                "recipient_id": str(r.recipient_id) if r.recipient_id else None,
                "channel": r.channel,
                "priority": r.priority,
                "payload": r.payload,
                "status": r.status,
                "provider": r.provider,
                "attempts": r.attempts,
                "last_error": r.last_error,
                "provider_message_id": r.provider_message_id,
                "scheduled_at": r.scheduled_at.isoformat() if r.scheduled_at else None,
                "sent_at": r.sent_at.isoformat() if r.sent_at else None,
                "delivered_at": r.delivered_at.isoformat() if r.delivered_at else None,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            }
            for r in rows
        ]

        return {
            "recipient_id": str(recipient_id),
            "total": total,
            "limit": limit,
            "offset": offset,
            "items": items,
        }
''')
