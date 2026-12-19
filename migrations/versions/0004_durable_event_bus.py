"""Add event_outbox, event_consumer_checkpoints, and event_dead_letter tables.

Revision ID: 0004_durable_event_bus
Revises: 0003_panel_permissions
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_durable_event_bus"
down_revision: str | None = "0003_panel_permissions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "event_outbox",
        sa.Column("seq_id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("event_id", sa.String(length=128), nullable=False, unique=True),
        sa.Column("installation_id", sa.String(length=128), nullable=False),
        sa.Column("topic", sa.String(length=256), nullable=False),
        sa.Column("partition_key", sa.String(length=256), nullable=True),
        sa.Column("tenant", sa.String(length=128), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("available_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claimed_by", sa.String(length=128), nullable=True),
        sa.Column("claimed_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_event_outbox_status_avail",
        "event_outbox",
        ["status", "available_at", "seq_id"],
    )
    op.create_index(
        "ix_event_outbox_inst_topic_seq",
        "event_outbox",
        ["installation_id", "topic", "seq_id"],
    )

    op.create_table(
        "event_consumer_checkpoints",
        sa.Column("consumer_group", sa.String(length=128), primary_key=True),
        sa.Column("event_id", sa.String(length=128), primary_key=True),
        sa.Column("seq_id", sa.BigInteger(), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "event_dead_letter",
        sa.Column("event_id", sa.String(length=128), primary_key=True),
        sa.Column("seq_id", sa.BigInteger(), nullable=False),
        sa.Column("installation_id", sa.String(length=128), nullable=False),
        sa.Column("topic", sa.String(length=256), nullable=False),
        sa.Column("tenant", sa.String(length=128), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("failed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("replayed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_event_dlq_inst_failed",
        "event_dead_letter",
        ["installation_id", "failed_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_event_dlq_inst_failed", table_name="event_dead_letter")
    op.drop_table("event_dead_letter")
    op.drop_table("event_consumer_checkpoints")
    op.drop_index("ix_event_outbox_inst_topic_seq", table_name="event_outbox")
    op.drop_index("ix_event_outbox_status_avail", table_name="event_outbox")
    op.drop_table("event_outbox")
