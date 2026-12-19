"""Add allow_writes, temporal_base_url, webhook_secret_ref and broker_notification_events.

Revision ID: 0002_writes_push_ngsi_v2
Revises: 0001_initial_schema
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_writes_push_ngsi_v2"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "broker_connections",
        sa.Column("allow_writes", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "broker_connections",
        sa.Column("temporal_base_url", sa.String(length=512), nullable=True),
    )
    op.add_column(
        "broker_connections",
        sa.Column("webhook_secret_ref", sa.String(length=256), nullable=True),
    )

    op.create_table(
        "broker_notification_events",
        sa.Column("event_id", sa.String(length=128), primary_key=True),
        sa.Column("installation_id", sa.String(length=128), nullable=False),
        sa.Column("broker_id", sa.String(length=128), nullable=False),
        sa.Column("tenant", sa.String(length=128), nullable=True),
        sa.Column("subscription_id", sa.String(length=256), nullable=True),
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("entity_ids", sa.JSON(), nullable=False),
        sa.Column("entity_types", sa.JSON(), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_broker_events_inst_broker_time",
        "broker_notification_events",
        ["installation_id", "broker_id", "received_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_broker_events_inst_broker_time", table_name="broker_notification_events")
    op.drop_table("broker_notification_events")
    op.drop_column("broker_connections", "webhook_secret_ref")
    op.drop_column("broker_connections", "temporal_base_url")
    op.drop_column("broker_connections", "allow_writes")
