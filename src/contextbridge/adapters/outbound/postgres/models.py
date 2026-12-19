"""SQLAlchemy 2.x ORM models for ContextBridge MCP metadata and Marketplace state."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Declarative base for ContextBridge PostgreSQL schema."""


class OrganizationRow(Base):
    __tablename__ = "organizations"

    org_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    slug: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    billing_subject_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    owner_subject: Mapped[str] = mapped_column(String(256), nullable=False)
    require_distinct_approver: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    audit_retention_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class OrganizationMemberRow(Base):
    __tablename__ = "organization_members"
    __table_args__ = (
        UniqueConstraint("org_id", "issuer", "external_subject", name="uq_org_member_identity"),
        Index("ix_org_members_subject", "issuer", "external_subject"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    org_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("organizations.org_id", ondelete="CASCADE"), nullable=False
    )
    issuer: Mapped[str] = mapped_column(String(256), nullable=False)
    external_subject: Mapped[str] = mapped_column(String(256), nullable=False)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    role: Mapped[str] = mapped_column(String(32), default="viewer", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    joined_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    invited_by: Mapped[str | None] = mapped_column(String(256), nullable=True)


class OrganizationInvitationRow(Base):
    __tablename__ = "organization_invitations"

    invite_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    org_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("organizations.org_id", ondelete="CASCADE"), nullable=False
    )
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    invited_by: Mapped[str] = mapped_column(String(256), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_by_subject: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class OrganizationGroupRow(Base):
    __tablename__ = "organization_groups"
    __table_args__ = (UniqueConstraint("org_id", "name", name="uq_org_group_name"),)

    group_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    org_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("organizations.org_id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    allowed_broker_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    allowed_tenants: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)


class OrganizationGroupMemberRow(Base):
    __tablename__ = "organization_group_members"

    group_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("organization_groups.group_id", ondelete="CASCADE"),
        primary_key=True,
    )
    issuer: Mapped[str] = mapped_column(String(256), primary_key=True)
    external_subject: Mapped[str] = mapped_column(String(256), primary_key=True)


class InstallationRow(Base):
    __tablename__ = "installations"

    installation_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    organization_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("organizations.org_id", ondelete="CASCADE"),
        default="org-default",
        nullable=False,
    )
    slug: Mapped[str] = mapped_column(String(128), default="default", nullable=False)
    environment: Mapped[str] = mapped_column(String(32), default="production", nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    owner_subject: Mapped[str | None] = mapped_column(String(256), nullable=True)
    marketplace_enforced: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    permissions_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    abac_rules_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class BrokerConnectionRow(Base):
    __tablename__ = "broker_connections"

    installation_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("installations.installation_id", ondelete="CASCADE"),
        primary_key=True,
    )
    broker_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    vendor: Mapped[str] = mapped_column(String(32), nullable=False)
    base_url: Mapped[str] = mapped_column(String(512), nullable=False)
    allowed_tenants: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    allowed_context_urls: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    auth_mode: Mapped[str] = mapped_column(String(32), default="none", nullable=False)
    secret_ref: Mapped[str | None] = mapped_column(String(256), nullable=True)
    allow_writes: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    allow_deletes: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    allow_subscription_writes: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    allow_temporal: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    temporal_base_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    webhook_secret_ref: Mapped[str | None] = mapped_column(String(256), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    capabilities_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    last_probed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_probe_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)


class AccountIdentityRow(Base):
    __tablename__ = "account_identities"
    __table_args__ = (UniqueConstraint("issuer", "external_subject", name="uq_account_issuer_sub"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    issuer: Mapped[str] = mapped_column(String(256), nullable=False)
    external_subject: Mapped[str] = mapped_column(String(256), nullable=False)
    installation_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("installations.installation_id", ondelete="CASCADE"), nullable=False
    )
    locale: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    roles: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class MarketplaceSubscriptionSnapshotRow(Base):
    __tablename__ = "marketplace_subscription_snapshot"
    __table_args__ = (
        UniqueConstraint("issuer", "subject_id", "application_id", name="uq_sub_issuer_sub_app"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    issuer: Mapped[str] = mapped_column(String(256), nullable=False)
    subject_id: Mapped[str] = mapped_column(String(256), nullable=False)
    application_id: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(64), nullable=False)
    price_model_type: Mapped[str | None] = mapped_column(String(64), nullable=True)
    subscription_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    price_model_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    price_model_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source_event_id: Mapped[str | None] = mapped_column(String(200), nullable=True)


class MarketplaceWebhookInboxRow(Base):
    __tablename__ = "marketplace_webhook_inbox"

    event_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    signature_verified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    payload_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    processing_status: Mapped[str] = mapped_column(String(32), default="received", nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_code: Mapped[str | None] = mapped_column(String(64), nullable=True)


class UsageOutboxRow(Base):
    __tablename__ = "usage_outbox"

    identifier: Mapped[str] = mapped_column(String(150), primary_key=True)
    subject_id: Mapped[str] = mapped_column(String(256), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    price_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    billing_subject_id: Mapped[str | None] = mapped_column(String(256), nullable=True)


class AuditEventRow(Base):
    __tablename__ = "audit_events"
    __table_args__ = (Index("ix_audit_install_time", "installation_id", "occurred_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    installation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    subject: Mapped[str] = mapped_column(String(256), nullable=False)
    client_id: Mapped[str] = mapped_column(String(256), nullable=False)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    broker_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    tenant: Mapped[str | None] = mapped_column(String(128), nullable=True)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)


class DashboardSessionRow(Base):
    __tablename__ = "dashboard_sessions"

    session_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    issuer: Mapped[str] = mapped_column(String(256), nullable=False)
    subject: Mapped[str] = mapped_column(String(256), nullable=False)
    installation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    active_org_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    locale: Mapped[str] = mapped_column(String(16), default="en", nullable=False)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    roles: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    access_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class BrokerNotificationEventRow(Base):
    __tablename__ = "broker_notification_events"
    __table_args__ = (
        Index("ix_broker_events_inst_broker_time", "installation_id", "broker_id", "received_at"),
    )

    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    installation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    broker_id: Mapped[str] = mapped_column(String(128), nullable=False)
    tenant: Mapped[str | None] = mapped_column(String(128), nullable=True)
    subscription_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    notified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    entity_ids: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    entity_types: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class EventOutboxRow(Base):
    __tablename__ = "event_outbox"
    __table_args__ = (
        Index("ix_event_outbox_status_avail", "status", "available_at", "seq_id"),
        Index("ix_event_outbox_inst_topic_seq", "installation_id", "topic", "seq_id"),
    )

    seq_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    event_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    installation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    topic: Mapped[str] = mapped_column(String(256), nullable=False)
    partition_key: Mapped[str | None] = mapped_column(String(256), nullable=True)
    tenant: Mapped[str | None] = mapped_column(String(128), nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    claimed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    claimed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class EventConsumerCheckpointRow(Base):
    __tablename__ = "event_consumer_checkpoints"

    consumer_group: Mapped[str] = mapped_column(String(128), primary_key=True)
    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    seq_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), nullable=False
    )
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class EventDeadLetterRow(Base):
    __tablename__ = "event_dead_letter"
    __table_args__ = (Index("ix_event_dlq_inst_failed", "installation_id", "failed_at"),)

    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    seq_id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), nullable=False
    )
    installation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    topic: Mapped[str] = mapped_column(String(256), nullable=False)
    tenant: Mapped[str | None] = mapped_column(String(128), nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error_message: Mapped[str] = mapped_column(Text, nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False)
    failed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    replayed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class WriteApprovalRequestRow(Base):
    __tablename__ = "write_approval_requests"
    __table_args__ = (
        Index("ix_write_approvals_inst_status", "installation_id", "status", "created_at"),
    )

    approval_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    installation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    requester_subject: Mapped[str] = mapped_column(String(256), nullable=False)
    broker_id: Mapped[str] = mapped_column(String(128), nullable=False)
    tenant: Mapped[str | None] = mapped_column(String(128), nullable=True)
    operation_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[str] = mapped_column(String(512), nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    approver_subject: Mapped[str | None] = mapped_column(String(256), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_note: Mapped[str | None] = mapped_column(String(500), nullable=True)


class IoTAgentConnectionRow(Base):
    __tablename__ = "iot_agent_connections"

    installation_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("installations.installation_id", ondelete="CASCADE"),
        primary_key=True,
    )
    agent_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    protocol: Mapped[str] = mapped_column(String(32), nullable=False)
    base_url: Mapped[str] = mapped_column(String(512), nullable=False)
    broker_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    allowed_tenants: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    auth_mode: Mapped[str] = mapped_column(String(32), default="none", nullable=False)
    secret_ref: Mapped[str | None] = mapped_column(String(256), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    version: Mapped[str | None] = mapped_column(String(128), nullable=True)
    capabilities_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    last_probed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_probe_ok: Mapped[bool | None] = mapped_column(Boolean, nullable=True)


class DeviceTwinMappingRow(Base):
    __tablename__ = "device_twin_mappings"
    __table_args__ = (
        Index("ix_device_mappings_inst_asset", "installation_id", "asset_id"),
        Index("ix_device_mappings_inst_entity", "installation_id", "entity_id"),
    )

    installation_id: Mapped[str] = mapped_column(
        String(128),
        ForeignKey("installations.installation_id", ondelete="CASCADE"),
        primary_key=True,
    )
    agent_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    device_id: Mapped[str] = mapped_column(String(256), primary_key=True)
    entity_id: Mapped[str] = mapped_column(String(512), primary_key=True)
    broker_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    entity_type: Mapped[str | None] = mapped_column(String(256), nullable=True)
    asset_id: Mapped[str | None] = mapped_column(String(256), nullable=True)
    parent_entity_id: Mapped[str | None] = mapped_column(String(512), nullable=True)
    location: Mapped[str | None] = mapped_column(String(256), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class OidcPendingAttemptRow(Base):
    __tablename__ = "oidc_pending_attempts"
    __table_args__ = (Index("ix_oidc_pending_expires_at", "expires_at"),)

    state: Mapped[str] = mapped_column(String(128), primary_key=True)
    nonce: Mapped[str] = mapped_column(String(128), nullable=False)
    code_verifier: Mapped[str] = mapped_column(String(256), nullable=False)
    redirect_uri: Mapped[str] = mapped_column(String(512), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
