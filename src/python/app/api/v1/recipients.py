"""GET /api/v1/recipients/{id}/notifications: история уведомлений получателя."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Security
from sqlalchemy import func, select

from app.api.auth import api_key_auth
from app.db.models import Notification as NotificationModel
from app.db.session import SessionLocal

router = APIRouter(prefix="/recipients", tags=["recipients"])


@router.get(
    "/{recipient_id}/notifications",
    dependencies=[Security(api_key_auth)],
)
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
