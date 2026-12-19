"""Add panel-managed installation permissions_json and granular broker permission columns.

Revision ID: 0003_panel_permissions
Revises: 0002_writes_push_ngsi_v2
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_panel_permissions"
down_revision: str | None = "0002_writes_push_ngsi_v2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "installations",
        sa.Column(
            "permissions_json",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
    )
    op.add_column(
        "broker_connections",
        sa.Column("allow_deletes", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "broker_connections",
        sa.Column(
            "allow_subscription_writes",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column(
        "broker_connections",
        sa.Column("allow_temporal", sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade() -> None:
    op.drop_column("broker_connections", "allow_temporal")
    op.drop_column("broker_connections", "allow_subscription_writes")
    op.drop_column("broker_connections", "allow_deletes")
    op.drop_column("installations", "permissions_json")
