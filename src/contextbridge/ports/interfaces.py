"""Outbound port interfaces (Protocols) decoupling Application from Infrastructure."""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from contextbridge.domain import (
    ApprovalStatus,
    BrokerCapabilities,
    BrokerNotificationEvent,
    BrokerProfile,
    BrokerVendor,
    DeadLetterEventRecord,
    DeviceEntityMapping,
    EntityQuery,
    EntityResultPage,
    EventEnvelope,
    Installation,
    InstallationPermissions,
    IoTAgentCapabilities,
    IoTAgentProfile,
    Organization,
    OrganizationGroup,
    OrganizationInvitation,
    OrganizationMember,
    OrgRole,
    RegisteredDevice,
    SubscriptionSnapshot,
    TemporalEntityQuery,
    WriteApprovalRequest,
)


@dataclass(frozen=True)
class BrokerCredentials:
    """Resolved outbound credential material (never logged or returned to MCP callers)."""

    headers: dict[str, str]


@dataclass(frozen=True)
class AuditRecord:
    """Redacted operational/security audit record (no secrets or raw entity payloads)."""

    occurred_at: datetime
    installation_id: str
    subject: str
    client_id: str
    action: str
    broker_id: str | None
    tenant: str | None
    decision: str
    error_code: str | None
    latency_ms: int
    trace_id: str | None = None
    request_id: str | None = None
    metadata: dict[str, Any] | None = None


@dataclass(frozen=True)
class UsageOutboxRecord:
    """Durable idempotent usage metering record queued for Gatekeeper submission."""

    identifier: str
    subject_id: str
    quantity: int
    unit: str
    created_at: datetime
    sent_at: datetime | None = None
    attempt_count: int = 0
    last_error_code: str | None = None
    price_id: str | None = None
    billing_subject_id: str | None = None


class BrokerPort(Protocol):
    """Port implemented independently by Orion-LD, Stellio, and Scorpio adapters."""

    vendor: BrokerVendor

    async def probe_capabilities(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
    ) -> tuple[BrokerCapabilities, str | None]: ...

    async def list_types(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        keyword: str | None,
        limit: int,
    ) -> list[dict[str, Any]]: ...

    async def get_type_info(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        type_name: str,
        tenant: str | None,
    ) -> dict[str, Any]: ...

    async def list_attributes(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        keyword: str | None,
        limit: int,
    ) -> list[dict[str, Any]]: ...

    async def get_entity(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        entity_id: str,
        tenant: str | None,
        pick: tuple[str, ...],
        omit: tuple[str, ...],
        projection: str,
    ) -> dict[str, Any]: ...

    async def query_entities(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        query: EntityQuery,
        effective_tenant: str | None,
    ) -> EntityResultPage: ...

    async def query_temporal_entities(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        query: TemporalEntityQuery,
        effective_tenant: str | None,
    ) -> EntityResultPage: ...

    async def list_subscriptions(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        limit: int,
        offset: int,
        max_response_bytes: int,
    ) -> EntityResultPage: ...

    async def get_subscription(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        subscription_id: str,
        tenant: str | None,
    ) -> dict[str, Any]: ...

    async def upsert_entity(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        entity: dict[str, Any],
        tenant: str | None,
    ) -> dict[str, Any]: ...

    async def patch_entity(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        entity_id: str,
        attributes: dict[str, Any],
        tenant: str | None,
    ) -> dict[str, Any]: ...

    async def delete_entity(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        entity_id: str,
        tenant: str | None,
    ) -> dict[str, Any]: ...

    async def create_subscription(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        subscription: dict[str, Any],
        tenant: str | None,
    ) -> dict[str, Any]: ...

    async def delete_subscription(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        subscription_id: str,
        tenant: str | None,
    ) -> dict[str, Any]: ...


class SmartDataModelsPort(Protocol):
    """Offline-safe JSON-LD context and Smart Data Model schema catalog port."""

    def validate_context_urls(
        self,
        context_urls: tuple[str, ...],
        *,
        broker_allowlist: tuple[str, ...],
    ) -> list[str]: ...

    def compact_entity(
        self,
        entity: dict[str, Any],
        *,
        context_urls: tuple[str, ...],
    ) -> dict[str, Any]: ...

    def list_bundled_models(self, *, keyword: str | None = None) -> list[dict[str, Any]]: ...

    def get_bundled_model(self, model_name: str) -> dict[str, Any] | None: ...

    def validate_entity_against_model(
        self, entity: dict[str, Any], *, model_name: str | None = None
    ) -> dict[str, Any]: ...


class SecretStorePort(Protocol):
    """Resolves broker credentials without persisting plaintext secrets in config/DB."""

    async def resolve_broker_credentials(
        self,
        profile: BrokerProfile,
        *,
        subject_token: str | None = None,
    ) -> BrokerCredentials: ...


class RepositoryPort(Protocol):
    """Installation-scoped persistence port."""

    def quota_lock(self, scope: str) -> AbstractAsyncContextManager[None]:
        """Serialize count-then-create sequences for one quota scope across all replicas."""
        ...

    async def get_installation(self, installation_id: str) -> Installation | None: ...

    async def update_installation_permissions(
        self, installation_id: str, permissions: InstallationPermissions
    ) -> InstallationPermissions: ...

    async def list_brokers(self, installation_id: str) -> list[BrokerProfile]: ...

    async def get_broker(self, installation_id: str, broker_id: str) -> BrokerProfile | None: ...

    async def upsert_broker(self, profile: BrokerProfile) -> BrokerProfile: ...

    async def get_subscription_snapshot(
        self,
        *,
        issuer: str,
        external_subject: str,
    ) -> SubscriptionSnapshot | None: ...

    async def upsert_subscription_snapshot(
        self,
        *,
        issuer: str,
        snapshot: SubscriptionSnapshot,
    ) -> None: ...

    async def record_webhook_event_if_new(
        self,
        *,
        event_id: str,
        event_type: str,
        payload_hash: str,
    ) -> bool: ...

    async def mark_webhook_status(
        self,
        *,
        event_id: str,
        status: str,
        failure_code: str | None = None,
    ) -> None: ...

    async def append_audit(self, record: AuditRecord) -> None: ...

    async def list_audit_events(
        self,
        installation_id: str,
        *,
        limit: int = 50,
    ) -> list[AuditRecord]: ...

    async def enqueue_usage_event(self, record: UsageOutboxRecord) -> None: ...

    async def list_pending_usage_events(
        self, *, limit: int = 100, subject_id: str | None = None
    ) -> list[UsageOutboxRecord]: ...

    async def mark_usage_events_sent(
        self, *, identifiers: list[str], sent_at: datetime
    ) -> None: ...

    async def record_usage_dispatch_error(
        self, *, identifiers: list[str], error_code: str
    ) -> None: ...

    async def get_usage_summary(self, *, subject_id: str) -> dict[str, int]: ...

    async def append_broker_event(self, event: BrokerNotificationEvent) -> None: ...

    async def list_broker_events(
        self,
        installation_id: str,
        *,
        broker_id: str | None = None,
        tenant: str | None = None,
        subscription_id: str | None = None,
        limit: int = 20,
    ) -> list[BrokerNotificationEvent]: ...

    async def create_write_approval(
        self, request: WriteApprovalRequest
    ) -> WriteApprovalRequest: ...

    async def get_write_approval(
        self, installation_id: str, approval_id: str
    ) -> WriteApprovalRequest | None: ...

    async def list_write_approvals(
        self,
        installation_id: str,
        *,
        status: ApprovalStatus | None = None,
        limit: int = 50,
    ) -> list[WriteApprovalRequest]: ...

    async def decide_write_approval(
        self,
        installation_id: str,
        *,
        approval_id: str,
        approver_subject: str,
        approve: bool,
        decision_note: str | None = None,
        require_distinct_approver: bool = False,
    ) -> WriteApprovalRequest: ...

    async def consume_write_approval(
        self,
        installation_id: str,
        *,
        approval_id: str,
        requester_subject: str,
        broker_id: str,
        tenant: str | None,
        operation_type: str,
        target_id: str,
        payload_sha256: str,
    ) -> WriteApprovalRequest: ...

    async def list_iot_agents(self, installation_id: str) -> list[IoTAgentProfile]: ...

    async def get_iot_agent(
        self, installation_id: str, agent_id: str
    ) -> IoTAgentProfile | None: ...

    async def upsert_iot_agent(self, profile: IoTAgentProfile) -> IoTAgentProfile: ...

    async def upsert_device_mapping(self, mapping: DeviceEntityMapping) -> DeviceEntityMapping: ...

    async def list_device_mappings(
        self,
        installation_id: str,
        *,
        agent_id: str | None = None,
        asset_id: str | None = None,
        entity_id: str | None = None,
        limit: int = 100,
    ) -> list[DeviceEntityMapping]: ...

    async def get_organization(self, org_id: str) -> Organization | None: ...

    async def upsert_organization(self, org: Organization) -> Organization: ...

    async def list_organizations_for_user(
        self, *, issuer: str, external_subject: str
    ) -> list[tuple[Organization, OrganizationMember]]: ...

    async def count_organizations_for_billing_subject(self, billing_subject_id: str) -> int: ...

    async def create_workspace(
        self,
        *,
        org_id: str,
        installation_id: str,
        slug: str,
        display_name: str,
        environment: str = "production",
        marketplace_enforced: bool = False,
        owner_subject: str | None = None,
    ) -> Installation: ...

    async def list_workspaces(self, org_id: str) -> list[Installation]: ...

    async def update_workspace_abac_rules(
        self, installation_id: str, rules: list[dict[str, Any]]
    ) -> list[dict[str, Any]]: ...

    async def get_organization_member(
        self, *, org_id: str, issuer: str, external_subject: str
    ) -> OrganizationMember | None: ...

    async def upsert_organization_member(
        self, member: OrganizationMember
    ) -> OrganizationMember: ...

    async def list_organization_members(self, org_id: str) -> list[OrganizationMember]: ...

    async def update_member_role(
        self, *, org_id: str, issuer: str, external_subject: str, role: OrgRole
    ) -> OrganizationMember: ...

    async def remove_organization_member(
        self, *, org_id: str, issuer: str, external_subject: str
    ) -> None: ...

    async def create_invitation(
        self, invitation: OrganizationInvitation
    ) -> OrganizationInvitation: ...

    async def list_invitations(self, org_id: str) -> list[OrganizationInvitation]: ...

    async def revoke_invitation(self, *, org_id: str, invite_id: str) -> None: ...

    async def accept_invitation(
        self,
        *,
        token_hash: str,
        issuer: str,
        external_subject: str,
        email: str | None,
        display_name: str | None,
        now: datetime | None = None,
    ) -> OrganizationMember: ...

    async def upsert_organization_group(self, group: OrganizationGroup) -> OrganizationGroup: ...

    async def list_organization_groups(self, org_id: str) -> list[OrganizationGroup]: ...

    async def list_user_groups_for_org(
        self, *, org_id: str, issuer: str, external_subject: str
    ) -> list[OrganizationGroup]: ...

    async def get_default_workspace_for_user(
        self, *, issuer: str, external_subject: str
    ) -> str | None: ...

    async def set_default_workspace_for_user(
        self, *, issuer: str, external_subject: str, installation_id: str
    ) -> None: ...

    async def count_monthly_audit_calls(self, *, org_id: str, since: datetime) -> int: ...


class IoTAgentPort(Protocol):
    """Read-only FIWARE IoT Agent management & device discovery port."""

    async def probe_agent(
        self,
        profile: IoTAgentProfile,
        credentials: BrokerCredentials,
    ) -> tuple[IoTAgentCapabilities, str | None, dict[str, Any]]: ...

    async def list_services(
        self,
        profile: IoTAgentProfile,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        limit: int = 50,
    ) -> list[dict[str, Any]]: ...

    async def list_devices(
        self,
        profile: IoTAgentProfile,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[RegisteredDevice]: ...

    async def get_device(
        self,
        profile: IoTAgentProfile,
        credentials: BrokerCredentials,
        *,
        device_id: str,
        tenant: str | None,
    ) -> RegisteredDevice: ...


class AuditPort(Protocol):
    """Structured audit emitter port."""

    async def emit(self, record: AuditRecord) -> None: ...


class EventBusPort(Protocol):
    """Durable multi-replica event distribution, checkpoint, retry, and DLQ port."""

    async def start(self) -> None: ...

    async def stop(self) -> None: ...

    async def publish(self, envelope: EventEnvelope) -> int: ...

    async def consume_batch(
        self,
        consumer_group: str,
        *,
        topic_prefix: str | None = None,
        limit: int = 50,
        lease_seconds: int = 30,
    ) -> list[EventEnvelope]: ...

    async def ack(self, consumer_group: str, *, event_id: str) -> bool: ...

    async def nack(
        self,
        consumer_group: str,
        *,
        event_id: str,
        error: str,
        retry_delay_seconds: int = 5,
        max_attempts: int = 5,
    ) -> bool: ...

    async def poll_broadcast(
        self,
        since_seq: int,
        *,
        topic_prefix: str | None = None,
        limit: int = 100,
    ) -> list[EventEnvelope]: ...

    async def latest_sequence(self) -> int: ...

    async def wait_for_notification(self, timeout_seconds: float = 2.0) -> bool: ...

    async def list_dead_letters(
        self,
        installation_id: str,
        *,
        allowed_tenants: tuple[str, ...] = (),
        limit: int = 50,
    ) -> list[DeadLetterEventRecord]: ...

    async def replay_dead_letter(
        self,
        installation_id: str,
        *,
        event_id: str,
        allowed_tenants: tuple[str, ...] = (),
    ) -> bool: ...

    async def pending_count(self) -> int: ...
