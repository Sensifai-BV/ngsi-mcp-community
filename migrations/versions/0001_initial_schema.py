"""Initial PostgreSQL schema for ContextBridge MCP.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-11-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "installations",
        sa.Column("installation_id", sa.String(length=128), primary_key=True),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("owner_subject", sa.String(length=256), nullable=True),
        sa.Column("marketplace_enforced", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "broker_connections",
        sa.Column(
            "installation_id",
            sa.String(length=128),
            sa.ForeignKey("installations.installation_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("broker_id", sa.String(length=128), primary_key=True),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("vendor", sa.String(length=32), nullable=False),
        sa.Column("base_url", sa.String(length=512), nullable=False),
        sa.Column("allowed_tenants", sa.JSON(), nullable=False),
        sa.Column("allowed_context_urls", sa.JSON(), nullable=False),
        sa.Column("auth_mode", sa.String(length=32), nullable=False),
        sa.Column("secret_ref", sa.String(length=256), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("version", sa.String(length=128), nullable=True),
        sa.Column("capabilities_json", sa.JSON(), nullable=False),
        sa.Column("last_probed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_probe_ok", sa.Boolean(), nullable=True),
    )

    op.create_table(
        "account_identities",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("issuer", sa.String(length=256), nullable=False),
        sa.Column("external_subject", sa.String(length=256), nullable=False),
        sa.Column(
            "installation_id",
            sa.String(length=128),
            sa.ForeignKey("installations.installation_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("locale", sa.String(length=16), nullable=False, server_default="en"),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("display_name", sa.String(length=200), nullable=True),
        sa.Column("roles", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("issuer", "external_subject", name="uq_account_issuer_sub"),
    )

    op.create_table(
        "marketplace_subscription_snapshot",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("issuer", sa.String(length=256), nullable=False),
        sa.Column("subject_id", sa.String(length=256), nullable=False),
        sa.Column("application_id", sa.String(length=128), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column("price_model_type", sa.String(length=64), nullable=True),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_event_id", sa.String(length=200), nullable=True),
        sa.UniqueConstraint("issuer", "subject_id", "application_id", name="uq_sub_issuer_sub_app"),
    )

    op.create_table(
        "marketplace_webhook_inbox",
        sa.Column("event_id", sa.String(length=200), primary_key=True),
        sa.Column("event_type", sa.String(length=128), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("signature_verified_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload_hash", sa.String(length=128), nullable=False),
        sa.Column("processing_status", sa.String(length=32), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_code", sa.String(length=64), nullable=True),
    )

    op.create_table(
        "usage_outbox",
        sa.Column("identifier", sa.String(length=150), primary_key=True),
        sa.Column("subject_id", sa.String(length=256), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error_code", sa.String(length=64), nullable=True),
    )

    op.create_table(
        "audit_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("installation_id", sa.String(length=128), nullable=False),
        sa.Column("subject", sa.String(length=256), nullable=False),
        sa.Column("client_id", sa.String(length=256), nullable=False),
        sa.Column("action", sa.String(length=128), nullable=False),
        sa.Column("broker_id", sa.String(length=128), nullable=True),
        sa.Column("tenant", sa.String(length=128), nullable=True),
        sa.Column("decision", sa.String(length=32), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("trace_id", sa.String(length=64), nullable=True),
        sa.Column("request_id", sa.String(length=128), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
    )
    op.create_index("ix_audit_install_time", "audit_events", ["installation_id", "occurred_at"])

    op.create_table(
        "dashboard_sessions",
        sa.Column("session_id", sa.String(length=128), primary_key=True),
        sa.Column("issuer", sa.String(length=256), nullable=False),
        sa.Column("subject", sa.String(length=256), nullable=False),
        sa.Column("installation_id", sa.String(length=128), nullable=False),
        sa.Column("locale", sa.String(length=16), nullable=False, server_default="en"),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("display_name", sa.String(length=200), nullable=True),
        sa.Column("roles", sa.JSON(), nullable=False),
        sa.Column("access_token", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("dashboard_sessions")
    op.drop_index("ix_audit_install_time", table_name="audit_events")
    op.drop_table("audit_events")
    op.drop_table("usage_outbox")
    op.drop_table("marketplace_webhook_inbox")
    op.drop_table("marketplace_subscription_snapshot")
    op.drop_table("account_identities")
    op.drop_table("broker_connections")
    op.drop_table("installations")
