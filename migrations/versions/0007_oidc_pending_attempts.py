"""Add oidc_pending_attempts table for multi-replica stateless OIDC login.

Revision ID: 0007_oidc_pending_attempts
Revises: 0006_iot_agents_and_mappings
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_oidc_pending_attempts"
down_revision: str | None = "0006_iot_agents_and_mappings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "oidc_pending_attempts",
        sa.Column("state", sa.String(length=128), primary_key=True),
        sa.Column("nonce", sa.String(length=128), nullable=False),
        sa.Column("code_verifier", sa.String(length=256), nullable=False),
        sa.Column("redirect_uri", sa.String(length=512), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_oidc_pending_expires_at",
        "oidc_pending_attempts",
        ["expires_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_oidc_pending_expires_at", table_name="oidc_pending_attempts")
    op.drop_table("oidc_pending_attempts")
