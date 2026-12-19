"""Add iot_agent_connections and device_twin_mappings tables.

Revision ID: 0006_iot_agents_and_mappings
Revises: 0005_write_approvals
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_iot_agents_and_mappings"
down_revision: str | None = "0005_write_approvals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "iot_agent_connections",
        sa.Column(
            "installation_id",
            sa.String(length=128),
            sa.ForeignKey("installations.installation_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("agent_id", sa.String(length=128), primary_key=True),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("protocol", sa.String(length=32), nullable=False),
        sa.Column("base_url", sa.String(length=512), nullable=False),
        sa.Column("broker_id", sa.String(length=128), nullable=True),
        sa.Column("allowed_tenants", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("auth_mode", sa.String(length=32), nullable=False, server_default="none"),
        sa.Column("secret_ref", sa.String(length=256), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("version", sa.String(length=128), nullable=True),
        sa.Column("capabilities_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("last_probed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_probe_ok", sa.Boolean(), nullable=True),
    )

    op.create_table(
        "device_twin_mappings",
        sa.Column(
            "installation_id",
            sa.String(length=128),
            sa.ForeignKey("installations.installation_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("agent_id", sa.String(length=128), primary_key=True),
        sa.Column("device_id", sa.String(length=256), primary_key=True),
        sa.Column("entity_id", sa.String(length=512), primary_key=True),
        sa.Column("broker_id", sa.String(length=128), nullable=True),
        sa.Column("entity_type", sa.String(length=256), nullable=True),
        sa.Column("asset_id", sa.String(length=256), nullable=True),
        sa.Column("parent_entity_id", sa.String(length=512), nullable=True),
        sa.Column("location", sa.String(length=256), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_device_mappings_inst_asset",
        "device_twin_mappings",
        ["installation_id", "asset_id"],
    )
    op.create_index(
        "ix_device_mappings_inst_entity",
        "device_twin_mappings",
        ["installation_id", "entity_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_device_mappings_inst_entity", table_name="device_twin_mappings")
    op.drop_index("ix_device_mappings_inst_asset", table_name="device_twin_mappings")
    op.drop_table("device_twin_mappings")
    op.drop_table("iot_agent_connections")
