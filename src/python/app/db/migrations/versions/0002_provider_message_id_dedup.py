"""D-2: unique partial index on (channel, provider_message_id)

Implements the dedup leg of business-level exactly-once. Combined with
the existing two-level HTTP idempotency and the inbound delivered
webhook (D-1), this closes the loop: a notification can be sent and
ack'd exactly once.

We use a *partial* unique index because the column is NULL for
notifications that have not been sent yet (the provider has not
assigned an id). NULL values are not considered equal in PostgreSQL
unique indexes, so the constraint only applies once a
provider_message_id has been written.

Revision ID: 0002_provider_message_id_dedup
Revises: 0001_init
Create Date: 2026-01-02
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "0002_provider_message_id_dedup"
down_revision: Union[str, None] = "0001_init"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "uq_notifications_channel_provider_message_id",
        "notifications",
        ["channel", "provider_message_id"],
        unique=True,
        postgresql_where=op.inline_literal("provider_message_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_notifications_channel_provider_message_id",
        table_name="notifications",
    )
