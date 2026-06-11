"""IT-8: cancel scheduled notifications.

Adds ``notifications.cancelled_at`` (timestamp of the transition into
``status='cancelled'``). Nullable; NULL for notifications that have
never been cancelled. The primary signal of cancellation is
``status='cancelled'`` (added in the same migration as a string value;
no DB-level enum), and ``cancelled_at`` is for observability and audit.

No additional index: cancellation is a per-id operation, not a range
scan, so the existing PK index on ``notifications.id`` is sufficient.

Revision ID: 0003_notification_cancellation
Revises: 0002_provider_message_id_dedup
Create Date: 2026-01-04
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_notification_cancellation"
down_revision: Union[str, None] = "0002_provider_message_id_dedup"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "notifications",
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("notifications", "cancelled_at")
