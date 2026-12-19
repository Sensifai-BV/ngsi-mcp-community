"""Add write_approval_requests table for single-use human write approvals.

Revision ID: 0005_write_approvals
Revises: 0004_durable_event_bus
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_write_approvals"
down_revision: str | None = "0004_durable_event_bus"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "write_approval_requests",
        sa.Column("approval_id", sa.String(length=128), primary_key=True),
        sa.Column("installation_id", sa.String(length=128), nullable=False),
        sa.Column("requester_subject", sa.String(length=256), nullable=False),
        sa.Column("broker_id", sa.String(length=128), nullable=False),
        sa.Column("tenant", sa.String(length=128), nullable=True),
        sa.Column("operation_type", sa.String(length=64), nullable=False),
        sa.Column("target_id", sa.String(length=512), nullable=False),
        sa.Column("payload_sha256", sa.String(length=64), nullable=False),
        sa.Column("summary", sa.String(length=512), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("approver_subject", sa.String(length=256), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_note", sa.String(length=500), nullable=True),
    )
    op.create_index(
        "ix_write_approvals_inst_status",
        "write_approval_requests",
        ["installation_id", "status", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_write_approvals_inst_status", table_name="write_approval_requests")
    op.drop_table("write_approval_requests")
