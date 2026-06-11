"""POST/GET /api/v1/notifications."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Security
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.api.auth import api_key_auth
from app.core.config import settings
from app.db.models import Notification as NotificationModel
from app.db.models import NotificationStatusHistory
from app.db.session import SessionLocal
from app.domain.priority import Priority
from app.domain.status import Status
from app.services.notification_service import NotificationService
from app.services.webhook_dispatcher import dispatch as dispatch_webhook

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


class DeliveredWebhookRequest(BaseModel):
    """Тело POST-запроса от провайдера (или от consumer'а как webhook-bridge)
    для подтверждения, что notification доставлено получателю.

    ``provider_message_id`` — идентификатор, возвращённый провайдером
    в момент отправки. Опциональный, но если передан, должен совпадать
    с сохранённым в notification — защита от misdirected ack.
    """

    provider_message_id: str | None = None
    delivered_at: datetime | None = None


@router.post(
    "",
    status_code=202,
    response_model=CreateNotificationResponse,
    dependencies=[Security(api_key_auth)],
)
async def create_notification(
    body: CreateNotificationRequest, request: Request
) -> CreateNotificationResponse:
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


@router.get(
    "/{notification_id}",
    dependencies=[Security(api_key_auth)],
)
async def get_notification(notification_id: UUID) -> dict[str, Any]:
    async with SessionLocal() as session:
        row = await session.get(NotificationModel, notification_id)
        if row is None:
            raise HTTPException(status_code=404, detail={"error": "not_found"})
        return _to_dto(row)


@router.post(
    "/{notification_id}/cancel",
    dependencies=[Security(api_key_auth)],
    status_code=200,
)
async def cancel_notification(notification_id: UUID) -> dict[str, Any]:
    """Отменить запланированное уведомление (IT-8).

    Доступно только для уведомлений в статусе ``queued``. Повторный
    вызов на уже отменённом — идемпотентный 200 с ``status="noop"``.
    Попытка отменить ``sent``/``delivered``/``failed`` — 409.
    """
    service = NotificationService()
    return await service.cancel(notification_id)


@router.post(
    "/{notification_id}/delivered",
    dependencies=[Security(api_key_auth)],
)
async def mark_delivered(
    notification_id: UUID,
    body: DeliveredWebhookRequest | None = None,
    background_tasks: BackgroundTasks = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    """Webhook провайдера: подтверждение, что notification доставлено.

    Переход ``sent -> delivered``. Любое другое исходное состояние
    отклоняется 409. Идемпотентен: повторный вызов на уже доставленном
    notification возвращает текущий DTO со статусом 200.

    IT-3: при успешном переходе sent->delivered планирует
    fire-and-forget webhook клиенту (``NOTIFICATIONS_WEBHOOK_URL``)
    через ``BackgroundTasks``. Подпись HMAC-SHA256, retry при 5xx.
    Провайдер получает 200 немедленно, callback клиенту уходит
    асинхронно.
    """
    body = body or DeliveredWebhookRequest()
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
                raise HTTPException(
                    status_code=404, detail={"error": "not_found"}
                )

            if (
                body.provider_message_id is not None
                and row.provider_message_id is not None
                and body.provider_message_id != row.provider_message_id
            ):
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": "provider_message_id_mismatch",
                        "stored": row.provider_message_id,
                        "received": body.provider_message_id,
                    },
                )

            if row.status == Status.DELIVERED.value:
                # Idempotent replay — return current state.
                return _to_dto(row)

            if row.status != Status.SENT.value:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": "invalid_state_transition",
                        "current_status": row.status,
                        "required_status": Status.SENT.value,
                    },
                )

            now = body.delivered_at or datetime.now(timezone.utc)
            row.status = Status.DELIVERED.value
            row.delivered_at = now
            row.updated_at = now
            session.add(
                NotificationStatusHistory(
                    notification_id=row.id,
                    from_status=Status.SENT.value,
                    to_status=Status.DELIVERED.value,
                    meta={"provider": row.provider, "trace": "webhook"},
                )
            )

        await session.refresh(row)
        # IT-3: fire-and-forget webhook клиенту (см. docstring).
        if background_tasks is not None and settings.notifications_webhook_url:
            dto = _to_dto(row)
            background_tasks.add_task(
                dispatch_webhook,
                settings.notifications_webhook_url,
                "notification.delivered",
                dto,
            )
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
        "cancelled_at": row.cancelled_at.isoformat() if row.cancelled_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
