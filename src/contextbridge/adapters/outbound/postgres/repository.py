"""SQLAlchemy async PostgreSQL repository & in-memory test repository."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from contextbridge.adapters.outbound.postgres.models import (
    AccountIdentityRow,
    AuditEventRow,
    BrokerConnectionRow,
    BrokerNotificationEventRow,
    DeviceTwinMappingRow,
    InstallationRow,
    IoTAgentConnectionRow,
    MarketplaceSubscriptionSnapshotRow,
    MarketplaceWebhookInboxRow,
    OrganizationGroupMemberRow,
    OrganizationGroupRow,
    OrganizationInvitationRow,
    OrganizationMemberRow,
    OrganizationRow,
    UsageOutboxRow,
    WriteApprovalRequestRow,
)
from contextbridge.domain import (
    ApprovalStatus,
    BrokerAuthMode,
    BrokerCapabilities,
    BrokerNotificationEvent,
    BrokerProfile,
    BrokerVendor,
    CapabilitySupport,
    DeviceEntityMapping,
    DomainError,
    ErrorCode,
    Installation,
    InstallationPermissions,
    IoTAgentCapabilities,
    IoTAgentProfile,
    IoTAgentProtocol,
    Organization,
    OrganizationGroup,
    OrganizationInvitation,
    OrganizationMember,
    OrgRole,
    SubscriptionSnapshot,
    WriteApprovalRequest,
    normalize_org_role,
)
from contextbridge.ports import AuditRecord, RepositoryPort, UsageOutboxRecord


def _iot_caps_to_dict(caps: IoTAgentCapabilities) -> dict[str, Any]:
    return {
        "about_endpoint": caps.about_endpoint.value,
        "services_api": caps.services_api.value,
        "devices_api": caps.devices_api.value,
        "commands_support": caps.commands_support.value,
        "ngsi_version": caps.ngsi_version,
    }


def _dict_to_iot_caps(data: dict[str, Any]) -> IoTAgentCapabilities:
    def _cap(k: str) -> CapabilitySupport:
        raw = str(data.get(k, CapabilitySupport.NOT_TESTED.value))
        try:
            return CapabilitySupport(raw)
        except ValueError:
            return CapabilitySupport.NOT_TESTED

    return IoTAgentCapabilities(
        about_endpoint=_cap("about_endpoint"),
        services_api=_cap("services_api"),
        devices_api=_cap("devices_api"),
        commands_support=_cap("commands_support"),
        ngsi_version=str(data.get("ngsi_version", "v2")),
    )


def _row_to_iot_agent(row: IoTAgentConnectionRow) -> IoTAgentProfile:
    return IoTAgentProfile(
        agent_id=row.agent_id,
        installation_id=row.installation_id,
        display_name=row.display_name,
        protocol=IoTAgentProtocol(row.protocol),
        base_url=row.base_url,
        broker_id=row.broker_id,
        allowed_tenants=tuple(row.allowed_tenants or ()),
        auth_mode=BrokerAuthMode(row.auth_mode),
        secret_ref=row.secret_ref,
        enabled=row.enabled,
        version=row.version,
        capabilities=_dict_to_iot_caps(row.capabilities_json or {}),
        last_probed_at=row.last_probed_at,
        last_probe_ok=row.last_probe_ok,
    )


def _row_to_device_mapping(row: DeviceTwinMappingRow) -> DeviceEntityMapping:
    return DeviceEntityMapping(
        installation_id=row.installation_id,
        agent_id=row.agent_id,
        device_id=row.device_id,
        broker_id=row.broker_id,
        entity_id=row.entity_id,
        entity_type=row.entity_type,
        asset_id=row.asset_id,
        parent_entity_id=row.parent_entity_id,
        location=row.location,
        metadata=dict(row.metadata_json or {}),
    )


def _row_to_approval(row: WriteApprovalRequestRow) -> WriteApprovalRequest:
    return WriteApprovalRequest(
        approval_id=row.approval_id,
        installation_id=row.installation_id,
        requester_subject=row.requester_subject,
        broker_id=row.broker_id,
        tenant=row.tenant,
        operation_type=row.operation_type,
        target_id=row.target_id,
        payload_sha256=row.payload_sha256,
        summary=row.summary,
        status=ApprovalStatus(row.status),
        expires_at=row.expires_at,
        created_at=row.created_at,
        approver_subject=row.approver_subject,
        approved_at=row.approved_at,
        consumed_at=row.consumed_at,
        decision_note=row.decision_note,
    )


def _assert_not_self_approval(
    *,
    requester_subject: str,
    approver_subject: str,
    approve: bool,
    require_distinct_approver: bool = False,
) -> None:
    if approve and require_distinct_approver and requester_subject == approver_subject:
        raise DomainError(
            code=ErrorCode.FORBIDDEN,
            message="Requester cannot approve their own write request (separation of duties).",
            http_status=403,
        )


def _assert_approval_consumable(
    approval: WriteApprovalRequest | None,
    *,
    now: datetime,
    requester_subject: str,
    broker_id: str,
    tenant: str | None,
    operation_type: str,
    target_id: str,
    payload_sha256: str,
) -> None:
    if approval is None:
        raise DomainError(
            code=ErrorCode.APPROVAL_REQUIRED,
            message="Write approval transaction was not found for this installation.",
            http_status=403,
        )
    if approval.status == ApprovalStatus.CONSUMED or approval.consumed_at is not None:
        raise DomainError(
            code=ErrorCode.APPROVAL_REQUIRED,
            message="Write approval transaction has already been consumed (replay blocked).",
            http_status=403,
        )
    if approval.status == ApprovalStatus.REJECTED:
        raise DomainError(
            code=ErrorCode.APPROVAL_REQUIRED,
            message="Write approval transaction was rejected by an operator.",
            http_status=403,
        )
    if approval.expires_at <= now or approval.status == ApprovalStatus.EXPIRED:
        raise DomainError(
            code=ErrorCode.APPROVAL_REQUIRED,
            message="Write approval transaction has expired.",
            http_status=403,
        )
    if approval.status != ApprovalStatus.APPROVED:
        raise DomainError(
            code=ErrorCode.APPROVAL_REQUIRED,
            message="Write approval transaction is still pending human operator approval.",
            http_status=403,
            details={"approval_id": approval.approval_id, "status": approval.status.value},
        )
    if (
        approval.requester_subject != requester_subject
        or approval.broker_id != broker_id
        or approval.tenant != tenant
        or approval.operation_type != operation_type
        or approval.target_id != target_id
        or approval.payload_sha256 != payload_sha256
    ):
        raise DomainError(
            code=ErrorCode.FORBIDDEN,
            message="Write approval transaction does not match requester, target, or payload hash.",
            http_status=403,
        )


def _caps_to_dict(caps: BrokerCapabilities) -> dict[str, Any]:
    raw = asdict(caps)
    return {k: (v.value if isinstance(v, CapabilitySupport) else v) for k, v in raw.items()}


def _dict_to_caps(data: dict[str, Any]) -> BrokerCapabilities:
    def _sup(key: str) -> CapabilitySupport:
        raw = data.get(key, CapabilitySupport.NOT_TESTED.value)
        try:
            return CapabilitySupport(str(raw))
        except ValueError:
            return CapabilitySupport.NOT_TESTED

    return BrokerCapabilities(
        spec_level=str(data.get("spec_level", "NGSI-LD")),
        concise_option=_sup("concise_option"),
        key_values_option=_sup("key_values_option"),
        pick_omit=_sup("pick_omit"),
        geo_queries=_sup("geo_queries"),
        scope_q=_sup("scope_q"),
        language_property=_sup("language_property"),
        json_property=_sup("json_property"),
        temporal_api=_sup("temporal_api"),
        subscriptions_api=_sup("subscriptions_api"),
        list_attributes=_sup("list_attributes"),
        count_header=_sup("count_header"),
        source_identity=_sup("source_identity"),
        max_limit=int(data.get("max_limit", 100)),
    )


def _perms_to_dict(perms: InstallationPermissions) -> dict[str, bool]:
    return asdict(perms)


def _dict_to_perms(data: dict[str, Any] | None) -> InstallationPermissions:
    if not data:
        return InstallationPermissions()
    defaults = InstallationPermissions()
    return InstallationPermissions(
        allow_reads=bool(data.get("allow_reads", defaults.allow_reads)),
        allow_temporal_reads=bool(data.get("allow_temporal_reads", defaults.allow_temporal_reads)),
        allow_subscription_reads=bool(
            data.get("allow_subscription_reads", defaults.allow_subscription_reads)
        ),
        allow_webhook_push=bool(data.get("allow_webhook_push", defaults.allow_webhook_push)),
        allow_entity_writes=bool(data.get("allow_entity_writes", defaults.allow_entity_writes)),
        allow_entity_deletes=bool(data.get("allow_entity_deletes", defaults.allow_entity_deletes)),
        allow_subscription_writes=bool(
            data.get("allow_subscription_writes", defaults.allow_subscription_writes)
        ),
        allow_actuation_writes=bool(
            data.get("allow_actuation_writes", defaults.allow_actuation_writes)
        ),
        require_write_confirmation=bool(
            data.get("require_write_confirmation", defaults.require_write_confirmation)
        ),
        require_write_scope=bool(data.get("require_write_scope", defaults.require_write_scope)),
    )


def _row_to_broker(row: BrokerConnectionRow) -> BrokerProfile:
    return BrokerProfile(
        broker_id=row.broker_id,
        installation_id=row.installation_id,
        display_name=row.display_name,
        vendor=BrokerVendor(row.vendor),
        base_url=row.base_url,
        allowed_tenants=tuple(row.allowed_tenants or ()),
        allowed_context_urls=tuple(row.allowed_context_urls or ()),
        auth_mode=BrokerAuthMode(row.auth_mode),
        secret_ref=row.secret_ref,
        allow_writes=bool(row.allow_writes),
        allow_deletes=bool(row.allow_deletes),
        allow_subscription_writes=bool(row.allow_subscription_writes),
        allow_temporal=bool(row.allow_temporal),
        temporal_base_url=row.temporal_base_url,
        webhook_secret_ref=row.webhook_secret_ref,
        enabled=row.enabled,
        version=row.version,
        capabilities=_dict_to_caps(row.capabilities_json or {}),
        last_probed_at=row.last_probed_at,
        last_probe_ok=row.last_probe_ok,
    )


def _row_to_org(row: OrganizationRow) -> Organization:
    return Organization(
        org_id=row.org_id,
        slug=row.slug,
        display_name=row.display_name,
        owner_subject=row.owner_subject,
        billing_subject_id=row.billing_subject_id,
        require_distinct_approver=bool(row.require_distinct_approver),
        audit_retention_days=int(row.audit_retention_days),
        created_at=row.created_at,
    )


def _row_to_member(row: OrganizationMemberRow) -> OrganizationMember:
    return OrganizationMember(
        org_id=row.org_id,
        issuer=row.issuer,
        external_subject=row.external_subject,
        role=normalize_org_role(row.role),
        email=row.email,
        display_name=row.display_name,
        status=row.status,
        joined_at=row.joined_at,
        invited_by=row.invited_by,
    )


def _row_to_invitation(row: OrganizationInvitationRow) -> OrganizationInvitation:
    return OrganizationInvitation(
        invite_id=row.invite_id,
        org_id=row.org_id,
        email=row.email,
        role=normalize_org_role(row.role),
        token_hash=row.token_hash,
        invited_by=row.invited_by,
        status=row.status,
        expires_at=row.expires_at,
        accepted_at=row.accepted_at,
        accepted_by_subject=row.accepted_by_subject,
        created_at=row.created_at,
    )


def _row_to_installation(row: InstallationRow) -> Installation:
    return Installation(
        installation_id=row.installation_id,
        display_name=row.display_name,
        owner_subject=row.owner_subject,
        marketplace_enforced=row.marketplace_enforced,
        permissions=_dict_to_perms(row.permissions_json),
        organization_id=row.organization_id,
        slug=row.slug,
        environment=row.environment,
        abac_rules_json=row.abac_rules_json,
    )


_ROLE_RANK = {"viewer": 0, "operator": 1, "approver": 2, "admin": 3, "owner": 4}


def _higher_role(current: str, offered: str) -> str:
    return offered if _ROLE_RANK.get(offered, 0) > _ROLE_RANK.get(current, 0) else current


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _require_invited_email(invited: str | None, presented: str | None) -> None:
    """An invitation can only be accepted by the verified email address it was sent to."""
    if not invited:
        return
    if presented is None or presented.strip().lower() != invited.strip().lower():
        raise DomainError(
            code=ErrorCode.FORBIDDEN,
            message="This invitation was issued for a different email address. Sign in with "
            "the invited, verified email to accept it.",
            http_status=403,
        )


class PostgresRepository(RepositoryPort):
    """Installation & Organization-scoped PostgreSQL repository implementation."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._sf = session_factory

    @asynccontextmanager
    async def quota_lock(self, scope: str) -> AsyncIterator[None]:
        # Transaction-scoped advisory lock: held until this session's transaction ends, so two
        # replicas can never both count the same quota and then both insert past the limit.
        async with self._sf() as session, session.begin():
            await session.execute(
                text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"quota:{scope}"}
            )
            yield

    async def ensure_installation(self, installation: Installation) -> None:
        async with self._sf() as session:
            org_id = installation.organization_id or f"org-{installation.installation_id}"
            existing_org = await session.get(OrganizationRow, org_id)
            if existing_org is None:
                session.add(
                    OrganizationRow(
                        org_id=org_id,
                        slug=org_id.lower(),
                        display_name=installation.display_name,
                        billing_subject_id=installation.owner_subject,
                        owner_subject=installation.owner_subject or "system-owner",
                        require_distinct_approver=False,
                        audit_retention_days=30,
                    )
                )
            existing = await session.get(InstallationRow, installation.installation_id)
            if existing is None:
                session.add(
                    InstallationRow(
                        installation_id=installation.installation_id,
                        organization_id=org_id,
                        slug=installation.slug or installation.installation_id.lower(),
                        environment=installation.environment or "production",
                        display_name=installation.display_name,
                        owner_subject=installation.owner_subject,
                        marketplace_enforced=installation.marketplace_enforced,
                        permissions_json=_perms_to_dict(installation.permissions),
                        abac_rules_json=installation.abac_rules_json,
                    )
                )
            else:
                existing.display_name = installation.display_name
                existing.marketplace_enforced = installation.marketplace_enforced
            await session.commit()

    async def get_installation(self, installation_id: str) -> Installation | None:
        async with self._sf() as session:
            row = await session.get(InstallationRow, installation_id)
            if row is None:
                return None
            return _row_to_installation(row)

    async def update_installation_permissions(
        self, installation_id: str, permissions: InstallationPermissions
    ) -> InstallationPermissions:
        async with self._sf() as session:
            row = await session.get(InstallationRow, installation_id)
            if row is None:
                org_id = f"org-{installation_id}"
                if await session.get(OrganizationRow, org_id) is None:
                    session.add(
                        OrganizationRow(
                            org_id=org_id,
                            slug=org_id.lower(),
                            display_name="Default Installation",
                            owner_subject="system-owner",
                            require_distinct_approver=False,
                        )
                    )
                row = InstallationRow(
                    installation_id=installation_id,
                    organization_id=org_id,
                    slug=installation_id.lower(),
                    display_name="Default Installation",
                    permissions_json=_perms_to_dict(permissions),
                )
                session.add(row)
            else:
                row.permissions_json = _perms_to_dict(permissions)
            await session.commit()
            return _dict_to_perms(row.permissions_json)

    async def list_brokers(self, installation_id: str) -> list[BrokerProfile]:
        async with self._sf() as session:
            stmt = (
                select(BrokerConnectionRow)
                .where(BrokerConnectionRow.installation_id == installation_id)
                .order_by(BrokerConnectionRow.broker_id)
            )
            rows = (await session.scalars(stmt)).all()
            return [_row_to_broker(r) for r in rows]

    async def get_broker(self, installation_id: str, broker_id: str) -> BrokerProfile | None:
        async with self._sf() as session:
            stmt = select(BrokerConnectionRow).where(
                BrokerConnectionRow.installation_id == installation_id,
                BrokerConnectionRow.broker_id == broker_id,
            )
            row = await session.scalar(stmt)
            return _row_to_broker(row) if row is not None else None

    async def upsert_broker(self, profile: BrokerProfile) -> BrokerProfile:
        async with self._sf() as session:
            stmt = select(BrokerConnectionRow).where(
                BrokerConnectionRow.installation_id == profile.installation_id,
                BrokerConnectionRow.broker_id == profile.broker_id,
            )
            row = await session.scalar(stmt)
            if row is None:
                row = BrokerConnectionRow(
                    installation_id=profile.installation_id,
                    broker_id=profile.broker_id,
                    display_name=profile.display_name,
                    vendor=profile.vendor.value,
                    base_url=profile.base_url,
                    allowed_tenants=list(profile.allowed_tenants),
                    allowed_context_urls=list(profile.allowed_context_urls),
                    auth_mode=profile.auth_mode.value,
                    secret_ref=profile.secret_ref,
                    allow_writes=profile.allow_writes,
                    allow_deletes=profile.allow_deletes,
                    allow_subscription_writes=profile.allow_subscription_writes,
                    allow_temporal=profile.allow_temporal,
                    temporal_base_url=profile.temporal_base_url,
                    webhook_secret_ref=profile.webhook_secret_ref,
                    enabled=profile.enabled,
                    version=profile.version,
                    capabilities_json=_caps_to_dict(profile.capabilities),
                    last_probed_at=profile.last_probed_at,
                    last_probe_ok=profile.last_probe_ok,
                )
                session.add(row)
            else:
                row.display_name = profile.display_name
                row.vendor = profile.vendor.value
                row.base_url = profile.base_url
                row.allowed_tenants = list(profile.allowed_tenants)
                row.allowed_context_urls = list(profile.allowed_context_urls)
                row.auth_mode = profile.auth_mode.value
                row.secret_ref = profile.secret_ref
                row.allow_writes = profile.allow_writes
                row.allow_deletes = profile.allow_deletes
                row.allow_subscription_writes = profile.allow_subscription_writes
                row.allow_temporal = profile.allow_temporal
                row.temporal_base_url = profile.temporal_base_url
                row.webhook_secret_ref = profile.webhook_secret_ref
                row.enabled = profile.enabled
                row.version = profile.version
                row.capabilities_json = _caps_to_dict(profile.capabilities)
                row.last_probed_at = profile.last_probed_at
                row.last_probe_ok = profile.last_probe_ok
            await session.commit()
            return _row_to_broker(row)

    async def get_subscription_snapshot(
        self,
        *,
        issuer: str,
        external_subject: str,
    ) -> SubscriptionSnapshot | None:
        async with self._sf() as session:
            stmt = select(MarketplaceSubscriptionSnapshotRow).where(
                MarketplaceSubscriptionSnapshotRow.issuer == issuer,
                MarketplaceSubscriptionSnapshotRow.subject_id == external_subject,
            )
            row = await session.scalar(stmt)
            if row is None:
                return None
            return SubscriptionSnapshot(
                subject_id=row.subject_id,
                application_id=row.application_id,
                status=row.status,
                price_model_type=row.price_model_type,
                as_of=row.as_of,
                source_event_id=row.source_event_id,
                subscription_id=row.subscription_id,
                price_model_id=row.price_model_id,
                price_model_name=row.price_model_name,
            )

    async def upsert_subscription_snapshot(
        self,
        *,
        issuer: str,
        snapshot: SubscriptionSnapshot,
    ) -> None:
        async with self._sf() as session:
            stmt = select(MarketplaceSubscriptionSnapshotRow).where(
                MarketplaceSubscriptionSnapshotRow.issuer == issuer,
                MarketplaceSubscriptionSnapshotRow.subject_id == snapshot.subject_id,
                MarketplaceSubscriptionSnapshotRow.application_id == snapshot.application_id,
            )
            row = await session.scalar(stmt)
            if row is None:
                session.add(
                    MarketplaceSubscriptionSnapshotRow(
                        issuer=issuer,
                        subject_id=snapshot.subject_id,
                        application_id=snapshot.application_id,
                        status=snapshot.status,
                        price_model_type=snapshot.price_model_type,
                        subscription_id=snapshot.subscription_id,
                        price_model_id=snapshot.price_model_id,
                        price_model_name=snapshot.price_model_name,
                        as_of=snapshot.as_of,
                        source_event_id=snapshot.source_event_id,
                    )
                )
            elif _as_utc(snapshot.as_of) >= _as_utc(row.as_of):
                # Ignore out-of-order deliveries: an older event must not overwrite a newer state
                # (e.g. a delayed "active" re-activating a cancelled subscription).
                row.status = snapshot.status
                row.price_model_type = snapshot.price_model_type
                row.subscription_id = snapshot.subscription_id
                row.price_model_id = snapshot.price_model_id
                row.price_model_name = snapshot.price_model_name
                row.as_of = snapshot.as_of
                row.source_event_id = snapshot.source_event_id
            await session.commit()

    async def record_webhook_event_if_new(
        self,
        *,
        event_id: str,
        event_type: str,
        payload_hash: str,
    ) -> bool:
        async with self._sf() as session:
            stmt = (
                pg_insert(MarketplaceWebhookInboxRow)
                .values(
                    event_id=event_id,
                    event_type=event_type,
                    payload_hash=payload_hash,
                    processing_status="received",
                )
                # A retry of an event whose processing failed re-claims it; anything else is a
                # duplicate. Without this a failed event was acknowledged as duplicate forever.
                .on_conflict_do_update(
                    index_elements=["event_id"],
                    set_={"processing_status": "received", "payload_hash": payload_hash},
                    where=MarketplaceWebhookInboxRow.processing_status == "failed",
                )
                .returning(MarketplaceWebhookInboxRow.event_id)
            )
            inserted = (await session.execute(stmt)).scalar_one_or_none()
            await session.commit()
            return inserted is not None

    async def mark_webhook_status(
        self,
        *,
        event_id: str,
        status: str,
        failure_code: str | None = None,
    ) -> None:
        async with self._sf() as session:
            row = await session.get(MarketplaceWebhookInboxRow, event_id)
            if row is not None:
                row.processing_status = status
                row.processed_at = datetime.now(UTC)
                row.failure_code = failure_code
                await session.commit()

    async def append_audit(self, record: AuditRecord) -> None:
        async with self._sf() as session:
            session.add(
                AuditEventRow(
                    occurred_at=record.occurred_at,
                    installation_id=record.installation_id,
                    subject=record.subject,
                    client_id=record.client_id,
                    action=record.action,
                    broker_id=record.broker_id,
                    tenant=record.tenant,
                    decision=record.decision,
                    error_code=record.error_code,
                    latency_ms=record.latency_ms,
                    trace_id=record.trace_id,
                    request_id=record.request_id,
                    metadata_json=record.metadata,
                )
            )
            await session.commit()

    async def list_audit_events(
        self,
        installation_id: str,
        *,
        limit: int = 50,
    ) -> list[AuditRecord]:
        async with self._sf() as session:
            stmt = (
                select(AuditEventRow)
                .where(AuditEventRow.installation_id == installation_id)
                .order_by(AuditEventRow.occurred_at.desc())
                .limit(max(1, min(limit, 200)))
            )
            rows = (await session.scalars(stmt)).all()
            return [
                AuditRecord(
                    occurred_at=r.occurred_at,
                    installation_id=r.installation_id,
                    subject=r.subject,
                    client_id=r.client_id,
                    action=r.action,
                    broker_id=r.broker_id,
                    tenant=r.tenant,
                    decision=r.decision,
                    error_code=r.error_code,
                    latency_ms=r.latency_ms,
                    trace_id=r.trace_id,
                    request_id=r.request_id,
                    metadata=r.metadata_json,
                )
                for r in rows
            ]

    async def enqueue_usage_event(self, record: UsageOutboxRecord) -> None:
        async with self._sf() as session:
            stmt = (
                pg_insert(UsageOutboxRow)
                .values(
                    identifier=record.identifier,
                    subject_id=record.subject_id,
                    quantity=record.quantity,
                    unit=record.unit,
                    created_at=record.created_at,
                    sent_at=record.sent_at,
                    attempt_count=record.attempt_count,
                    last_error_code=record.last_error_code,
                    price_id=record.price_id,
                    billing_subject_id=record.billing_subject_id,
                )
                .on_conflict_do_nothing(index_elements=[UsageOutboxRow.identifier])
            )
            await session.execute(stmt)
            await session.commit()

    async def list_pending_usage_events(
        self, *, limit: int = 100, subject_id: str | None = None
    ) -> list[UsageOutboxRecord]:
        async with self._sf() as session:
            stmt = select(UsageOutboxRow).where(UsageOutboxRow.sent_at.is_(None))
            if subject_id is not None:
                stmt = stmt.where(UsageOutboxRow.subject_id == subject_id)
            stmt = stmt.order_by(UsageOutboxRow.created_at.asc()).limit(max(1, min(limit, 1000)))
            rows = (await session.scalars(stmt)).all()
            return [
                UsageOutboxRecord(
                    identifier=r.identifier,
                    subject_id=r.subject_id,
                    quantity=r.quantity,
                    unit=r.unit,
                    created_at=r.created_at,
                    sent_at=r.sent_at,
                    attempt_count=r.attempt_count,
                    last_error_code=r.last_error_code,
                    price_id=r.price_id,
                    billing_subject_id=r.billing_subject_id,
                )
                for r in rows
            ]

    async def mark_usage_events_sent(self, *, identifiers: list[str], sent_at: datetime) -> None:
        if not identifiers:
            return
        async with self._sf() as session:
            stmt = (
                update(UsageOutboxRow)
                .where(UsageOutboxRow.identifier.in_(identifiers))
                .values(sent_at=sent_at, last_error_code=None)
            )
            await session.execute(stmt)
            await session.commit()

    async def record_usage_dispatch_error(self, *, identifiers: list[str], error_code: str) -> None:
        if not identifiers:
            return
        async with self._sf() as session:
            stmt = (
                update(UsageOutboxRow)
                .where(UsageOutboxRow.identifier.in_(identifiers))
                .values(
                    attempt_count=UsageOutboxRow.attempt_count + 1,
                    last_error_code=error_code[:64],
                )
            )
            await session.execute(stmt)
            await session.commit()

    async def get_usage_summary(self, *, subject_id: str) -> dict[str, int]:
        async with self._sf() as session:
            rows = (
                await session.execute(
                    select(
                        func.count(UsageOutboxRow.identifier),
                        func.count(UsageOutboxRow.sent_at),
                        func.coalesce(func.sum(UsageOutboxRow.quantity), 0),
                    ).where(UsageOutboxRow.subject_id == subject_id)
                )
            ).one()
            total_events = int(rows[0] or 0)
            sent_count = int(rows[1] or 0)
            return {
                "pending_count": max(0, total_events - sent_count),
                "sent_count": sent_count,
                "total_quantity": int(rows[2] or 0),
            }

    async def append_broker_event(self, event: BrokerNotificationEvent) -> None:
        async with self._sf() as session:
            session.add(
                BrokerNotificationEventRow(
                    event_id=event.event_id,
                    installation_id=event.installation_id,
                    broker_id=event.broker_id,
                    tenant=event.tenant,
                    subscription_id=event.subscription_id,
                    notified_at=event.notified_at,
                    entity_ids=list(event.entity_ids),
                    entity_types=list(event.entity_types),
                    payload_json=event.payload,
                    received_at=event.received_at,
                )
            )
            await session.commit()

    async def list_broker_events(
        self,
        installation_id: str,
        *,
        broker_id: str | None = None,
        tenant: str | None = None,
        subscription_id: str | None = None,
        limit: int = 20,
    ) -> list[BrokerNotificationEvent]:
        capped = max(1, min(limit, 100))
        async with self._sf() as session:
            stmt = select(BrokerNotificationEventRow).where(
                BrokerNotificationEventRow.installation_id == installation_id
            )
            if broker_id is not None:
                stmt = stmt.where(BrokerNotificationEventRow.broker_id == broker_id)
            if tenant is not None:
                stmt = stmt.where(BrokerNotificationEventRow.tenant == tenant)
            if subscription_id is not None:
                stmt = stmt.where(BrokerNotificationEventRow.subscription_id == subscription_id)
            stmt = stmt.order_by(BrokerNotificationEventRow.received_at.desc()).limit(capped)
            rows = (await session.scalars(stmt)).all()
            return [
                BrokerNotificationEvent(
                    event_id=r.event_id,
                    installation_id=r.installation_id,
                    broker_id=r.broker_id,
                    tenant=r.tenant,
                    subscription_id=r.subscription_id,
                    notified_at=r.notified_at,
                    entity_ids=tuple(r.entity_ids or ()),
                    entity_types=tuple(r.entity_types or ()),
                    payload=r.payload_json or {},
                    received_at=r.received_at,
                )
                for r in rows
            ]

    async def create_write_approval(self, request: WriteApprovalRequest) -> WriteApprovalRequest:
        async with self._sf() as session:
            row = WriteApprovalRequestRow(
                approval_id=request.approval_id,
                installation_id=request.installation_id,
                requester_subject=request.requester_subject,
                broker_id=request.broker_id,
                tenant=request.tenant,
                operation_type=request.operation_type,
                target_id=request.target_id,
                payload_sha256=request.payload_sha256,
                summary=request.summary,
                status=request.status.value,
                expires_at=request.expires_at,
                created_at=request.created_at,
                approver_subject=request.approver_subject,
                approved_at=request.approved_at,
                consumed_at=request.consumed_at,
                decision_note=request.decision_note,
            )
            session.add(row)
            await session.commit()
            return request

    async def get_write_approval(
        self, installation_id: str, approval_id: str
    ) -> WriteApprovalRequest | None:
        async with self._sf() as session:
            row = (
                await session.execute(
                    select(WriteApprovalRequestRow).where(
                        WriteApprovalRequestRow.installation_id == installation_id,
                        WriteApprovalRequestRow.approval_id == approval_id,
                    )
                )
            ).scalar_one_or_none()
            return _row_to_approval(row) if row is not None else None

    async def list_write_approvals(
        self,
        installation_id: str,
        *,
        status: ApprovalStatus | None = None,
        limit: int = 50,
    ) -> list[WriteApprovalRequest]:
        capped = max(1, min(limit, 100))
        async with self._sf() as session:
            stmt = select(WriteApprovalRequestRow).where(
                WriteApprovalRequestRow.installation_id == installation_id
            )
            if status is not None:
                stmt = stmt.where(WriteApprovalRequestRow.status == status.value)
            stmt = stmt.order_by(WriteApprovalRequestRow.created_at.desc()).limit(capped)
            rows = (await session.scalars(stmt)).all()
            return [_row_to_approval(r) for r in rows]

    async def decide_write_approval(
        self,
        installation_id: str,
        *,
        approval_id: str,
        approver_subject: str,
        approve: bool,
        decision_note: str | None = None,
        require_distinct_approver: bool = False,
    ) -> WriteApprovalRequest:
        now = datetime.now(UTC)
        async with self._sf() as session:
            row = (
                await session.execute(
                    select(WriteApprovalRequestRow)
                    .where(
                        WriteApprovalRequestRow.installation_id == installation_id,
                        WriteApprovalRequestRow.approval_id == approval_id,
                    )
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if row is None:
                raise DomainError(
                    code=ErrorCode.NOT_FOUND,
                    message=f"Approval request '{approval_id}' not found.",
                    http_status=404,
                )
            if row.status != ApprovalStatus.PENDING.value:
                raise DomainError(
                    code=ErrorCode.VALIDATION_FAILED,
                    message=f"Approval request '{approval_id}' is already '{row.status}'.",
                    http_status=409,
                )
            if row.expires_at <= now:
                row.status = ApprovalStatus.EXPIRED.value
                await session.commit()
                raise DomainError(
                    code=ErrorCode.VALIDATION_FAILED,
                    message=f"Approval request '{approval_id}' has expired.",
                    http_status=410,
                )
            _assert_not_self_approval(
                requester_subject=row.requester_subject,
                approver_subject=approver_subject,
                approve=approve,
                require_distinct_approver=require_distinct_approver,
            )
            row.status = ApprovalStatus.APPROVED.value if approve else ApprovalStatus.REJECTED.value
            row.approver_subject = approver_subject
            row.approved_at = now
            row.decision_note = decision_note[:500] if decision_note else None
            await session.commit()
            return _row_to_approval(row)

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
    ) -> WriteApprovalRequest:
        now = datetime.now(UTC)
        async with self._sf() as session:
            row = (
                await session.execute(
                    select(WriteApprovalRequestRow)
                    .where(
                        WriteApprovalRequestRow.installation_id == installation_id,
                        WriteApprovalRequestRow.approval_id == approval_id,
                    )
                    .with_for_update()
                )
            ).scalar_one_or_none()
            current = _row_to_approval(row) if row is not None else None
            if (
                row is not None
                and row.expires_at <= now
                and row.status
                in (
                    ApprovalStatus.PENDING.value,
                    ApprovalStatus.APPROVED.value,
                )
            ):
                row.status = ApprovalStatus.EXPIRED.value
                await session.commit()
                current = _row_to_approval(row)
            _assert_approval_consumable(
                current,
                now=now,
                requester_subject=requester_subject,
                broker_id=broker_id,
                tenant=tenant,
                operation_type=operation_type,
                target_id=target_id,
                payload_sha256=payload_sha256,
            )
            assert row is not None
            row.status = ApprovalStatus.CONSUMED.value
            row.consumed_at = now
            await session.commit()
            return _row_to_approval(row)

    async def list_iot_agents(self, installation_id: str) -> list[IoTAgentProfile]:
        async with self._sf() as session:
            stmt = (
                select(IoTAgentConnectionRow)
                .where(IoTAgentConnectionRow.installation_id == installation_id)
                .order_by(IoTAgentConnectionRow.agent_id)
            )
            rows = (await session.scalars(stmt)).all()
            return [_row_to_iot_agent(r) for r in rows]

    async def get_iot_agent(self, installation_id: str, agent_id: str) -> IoTAgentProfile | None:
        async with self._sf() as session:
            stmt = select(IoTAgentConnectionRow).where(
                IoTAgentConnectionRow.installation_id == installation_id,
                IoTAgentConnectionRow.agent_id == agent_id,
            )
            row = await session.scalar(stmt)
            return _row_to_iot_agent(row) if row is not None else None

    async def upsert_iot_agent(self, profile: IoTAgentProfile) -> IoTAgentProfile:
        async with self._sf() as session:
            stmt = select(IoTAgentConnectionRow).where(
                IoTAgentConnectionRow.installation_id == profile.installation_id,
                IoTAgentConnectionRow.agent_id == profile.agent_id,
            )
            row = await session.scalar(stmt)
            if row is None:
                row = IoTAgentConnectionRow(
                    installation_id=profile.installation_id,
                    agent_id=profile.agent_id,
                    display_name=profile.display_name,
                    protocol=profile.protocol.value,
                    base_url=profile.base_url,
                    broker_id=profile.broker_id,
                    allowed_tenants=list(profile.allowed_tenants),
                    auth_mode=profile.auth_mode.value,
                    secret_ref=profile.secret_ref,
                    enabled=profile.enabled,
                    version=profile.version,
                    capabilities_json=_iot_caps_to_dict(profile.capabilities),
                    last_probed_at=profile.last_probed_at,
                    last_probe_ok=profile.last_probe_ok,
                )
                session.add(row)
            else:
                row.display_name = profile.display_name
                row.protocol = profile.protocol.value
                row.base_url = profile.base_url
                row.broker_id = profile.broker_id
                row.allowed_tenants = list(profile.allowed_tenants)
                row.auth_mode = profile.auth_mode.value
                row.secret_ref = profile.secret_ref
                row.enabled = profile.enabled
                row.version = profile.version
                row.capabilities_json = _iot_caps_to_dict(profile.capabilities)
                row.last_probed_at = profile.last_probed_at
                row.last_probe_ok = profile.last_probe_ok
            await session.commit()
            return _row_to_iot_agent(row)

    async def upsert_device_mapping(self, mapping: DeviceEntityMapping) -> DeviceEntityMapping:
        now = datetime.now(UTC)
        async with self._sf() as session:
            stmt = select(DeviceTwinMappingRow).where(
                DeviceTwinMappingRow.installation_id == mapping.installation_id,
                DeviceTwinMappingRow.agent_id == mapping.agent_id,
                DeviceTwinMappingRow.device_id == mapping.device_id,
                DeviceTwinMappingRow.entity_id == mapping.entity_id,
            )
            row = await session.scalar(stmt)
            if row is None:
                row = DeviceTwinMappingRow(
                    installation_id=mapping.installation_id,
                    agent_id=mapping.agent_id,
                    device_id=mapping.device_id,
                    entity_id=mapping.entity_id,
                    broker_id=mapping.broker_id,
                    entity_type=mapping.entity_type,
                    asset_id=mapping.asset_id,
                    parent_entity_id=mapping.parent_entity_id,
                    location=mapping.location,
                    metadata_json=dict(mapping.metadata),
                    updated_at=now,
                )
                session.add(row)
            else:
                row.broker_id = mapping.broker_id
                row.entity_type = mapping.entity_type
                row.asset_id = mapping.asset_id
                row.parent_entity_id = mapping.parent_entity_id
                row.location = mapping.location
                row.metadata_json = dict(mapping.metadata)
                row.updated_at = now
            await session.commit()
            return _row_to_device_mapping(row)

    async def list_device_mappings(
        self,
        installation_id: str,
        *,
        agent_id: str | None = None,
        asset_id: str | None = None,
        entity_id: str | None = None,
        limit: int = 100,
    ) -> list[DeviceEntityMapping]:
        capped = max(1, min(limit, 500))
        async with self._sf() as session:
            stmt = select(DeviceTwinMappingRow).where(
                DeviceTwinMappingRow.installation_id == installation_id
            )
            if agent_id is not None:
                stmt = stmt.where(DeviceTwinMappingRow.agent_id == agent_id)
            if asset_id is not None:
                stmt = stmt.where(DeviceTwinMappingRow.asset_id == asset_id)
            if entity_id is not None:
                stmt = stmt.where(DeviceTwinMappingRow.entity_id == entity_id)
            stmt = stmt.order_by(
                DeviceTwinMappingRow.agent_id, DeviceTwinMappingRow.device_id
            ).limit(capped)
            rows = (await session.scalars(stmt)).all()
            return [_row_to_device_mapping(r) for r in rows]

    async def get_organization(self, org_id: str) -> Organization | None:
        async with self._sf() as session:
            row = await session.get(OrganizationRow, org_id)
            return _row_to_org(row) if row is not None else None

    async def upsert_organization(self, org: Organization) -> Organization:
        now = org.created_at or datetime.now(UTC)
        async with self._sf() as session:
            row = await session.get(OrganizationRow, org.org_id)
            if row is None:
                row = OrganizationRow(
                    org_id=org.org_id,
                    slug=org.slug,
                    display_name=org.display_name,
                    billing_subject_id=org.billing_subject_id,
                    owner_subject=org.owner_subject,
                    require_distinct_approver=org.require_distinct_approver,
                    audit_retention_days=org.audit_retention_days,
                    created_at=now,
                )
                session.add(row)
            else:
                row.slug = org.slug
                row.display_name = org.display_name
                row.billing_subject_id = org.billing_subject_id
                row.owner_subject = org.owner_subject
                row.require_distinct_approver = org.require_distinct_approver
                row.audit_retention_days = org.audit_retention_days
            await session.commit()
            return _row_to_org(row)

    async def list_organizations_for_user(
        self, *, issuer: str, external_subject: str
    ) -> list[tuple[Organization, OrganizationMember]]:
        async with self._sf() as session:
            stmt = (
                select(OrganizationRow, OrganizationMemberRow)
                .join(
                    OrganizationMemberRow,
                    OrganizationRow.org_id == OrganizationMemberRow.org_id,
                )
                .where(
                    OrganizationMemberRow.issuer == issuer,
                    OrganizationMemberRow.external_subject == external_subject,
                    OrganizationMemberRow.status == "active",
                )
                .order_by(OrganizationRow.created_at.asc())
            )
            rows = (await session.execute(stmt)).all()
            return [(_row_to_org(o), _row_to_member(m)) for o, m in rows]

    async def count_organizations_for_billing_subject(self, billing_subject_id: str) -> int:
        async with self._sf() as session:
            stmt = select(func.count(OrganizationRow.org_id)).where(
                OrganizationRow.billing_subject_id == billing_subject_id
            )
            return int((await session.execute(stmt)).scalar_one() or 0)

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
    ) -> Installation:
        async with self._sf() as session:
            org = await session.get(OrganizationRow, org_id)
            if org is None:
                raise DomainError(
                    code=ErrorCode.NOT_FOUND,
                    message=f"Organization '{org_id}' not found.",
                    http_status=404,
                )
            existing = await session.get(InstallationRow, installation_id)
            if existing is not None:
                raise DomainError(
                    code=ErrorCode.VALIDATION_FAILED,
                    message=f"Workspace '{installation_id}' already exists.",
                    http_status=409,
                )
            row = InstallationRow(
                installation_id=installation_id,
                organization_id=org_id,
                slug=slug,
                environment=environment,
                display_name=display_name,
                owner_subject=owner_subject,
                marketplace_enforced=marketplace_enforced,
                permissions_json=_perms_to_dict(InstallationPermissions()),
            )
            session.add(row)
            await session.commit()
            return _row_to_installation(row)

    async def list_workspaces(self, org_id: str) -> list[Installation]:
        async with self._sf() as session:
            stmt = (
                select(InstallationRow)
                .where(InstallationRow.organization_id == org_id)
                .order_by(InstallationRow.created_at.asc())
            )
            rows = (await session.scalars(stmt)).all()
            return [_row_to_installation(r) for r in rows]

    async def update_workspace_abac_rules(
        self, installation_id: str, rules: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        async with self._sf() as session:
            row = await session.get(InstallationRow, installation_id)
            if row is None:
                raise DomainError(
                    code=ErrorCode.NOT_FOUND,
                    message=f"Workspace '{installation_id}' not found.",
                    http_status=404,
                )
            row.abac_rules_json = list(rules)
            await session.commit()
            return list(row.abac_rules_json or [])

    async def get_organization_member(
        self, *, org_id: str, issuer: str, external_subject: str
    ) -> OrganizationMember | None:
        async with self._sf() as session:
            stmt = select(OrganizationMemberRow).where(
                OrganizationMemberRow.org_id == org_id,
                OrganizationMemberRow.issuer == issuer,
                OrganizationMemberRow.external_subject == external_subject,
            )
            row = await session.scalar(stmt)
            return _row_to_member(row) if row is not None else None

    async def upsert_organization_member(self, member: OrganizationMember) -> OrganizationMember:
        now = member.joined_at or datetime.now(UTC)
        async with self._sf() as session:
            stmt = select(OrganizationMemberRow).where(
                OrganizationMemberRow.org_id == member.org_id,
                OrganizationMemberRow.issuer == member.issuer,
                OrganizationMemberRow.external_subject == member.external_subject,
            )
            row = await session.scalar(stmt)
            if row is None:
                row = OrganizationMemberRow(
                    org_id=member.org_id,
                    issuer=member.issuer,
                    external_subject=member.external_subject,
                    email=member.email,
                    display_name=member.display_name,
                    role=member.role.value,
                    status=member.status,
                    joined_at=now,
                    invited_by=member.invited_by,
                )
                session.add(row)
            else:
                row.email = member.email or row.email
                row.display_name = member.display_name or row.display_name
                row.role = member.role.value
                row.status = member.status
            await session.commit()
            return _row_to_member(row)

    async def list_organization_members(self, org_id: str) -> list[OrganizationMember]:
        async with self._sf() as session:
            stmt = (
                select(OrganizationMemberRow)
                .where(OrganizationMemberRow.org_id == org_id)
                .order_by(OrganizationMemberRow.joined_at.asc())
            )
            rows = (await session.scalars(stmt)).all()
            return [_row_to_member(r) for r in rows]

    async def _ensure_not_last_owner(
        self, session: AsyncSession, *, org_id: str, target_subject: str
    ) -> None:
        stmt = select(OrganizationMemberRow).where(
            OrganizationMemberRow.org_id == org_id,
            OrganizationMemberRow.role == OrgRole.OWNER.value,
            OrganizationMemberRow.status == "active",
        )
        owners = (await session.scalars(stmt)).all()
        if len(owners) <= 1 and any(o.external_subject == target_subject for o in owners):
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message="Cannot demote or remove the sole remaining organization owner.",
                http_status=409,
            )

    async def update_member_role(
        self, *, org_id: str, issuer: str, external_subject: str, role: OrgRole
    ) -> OrganizationMember:
        async with self._sf() as session:
            stmt = select(OrganizationMemberRow).where(
                OrganizationMemberRow.org_id == org_id,
                OrganizationMemberRow.issuer == issuer,
                OrganizationMemberRow.external_subject == external_subject,
            )
            row = await session.scalar(stmt)
            if row is None:
                raise DomainError(
                    code=ErrorCode.NOT_FOUND,
                    message="Organization member not found.",
                    http_status=404,
                )
            if row.role == OrgRole.OWNER.value and role != OrgRole.OWNER:
                await self._ensure_not_last_owner(
                    session, org_id=org_id, target_subject=external_subject
                )
            row.role = role.value
            await session.commit()
            return _row_to_member(row)

    async def remove_organization_member(
        self, *, org_id: str, issuer: str, external_subject: str
    ) -> None:
        async with self._sf() as session:
            await self._ensure_not_last_owner(
                session, org_id=org_id, target_subject=external_subject
            )
            await session.execute(
                delete(OrganizationMemberRow).where(
                    OrganizationMemberRow.org_id == org_id,
                    OrganizationMemberRow.issuer == issuer,
                    OrganizationMemberRow.external_subject == external_subject,
                )
            )
            await session.commit()

    async def create_invitation(self, invitation: OrganizationInvitation) -> OrganizationInvitation:
        now = invitation.created_at or datetime.now(UTC)
        expires = invitation.expires_at or (now + timedelta(days=7))
        async with self._sf() as session:
            row = OrganizationInvitationRow(
                invite_id=invitation.invite_id,
                org_id=invitation.org_id,
                email=invitation.email,
                role=invitation.role.value,
                token_hash=invitation.token_hash,
                invited_by=invitation.invited_by,
                status=invitation.status,
                expires_at=expires,
                created_at=now,
            )
            session.add(row)
            await session.commit()
            return _row_to_invitation(row)

    async def list_invitations(self, org_id: str) -> list[OrganizationInvitation]:
        async with self._sf() as session:
            stmt = (
                select(OrganizationInvitationRow)
                .where(OrganizationInvitationRow.org_id == org_id)
                .order_by(OrganizationInvitationRow.created_at.desc())
            )
            rows = (await session.scalars(stmt)).all()
            return [_row_to_invitation(r) for r in rows]

    async def revoke_invitation(self, *, org_id: str, invite_id: str) -> None:
        async with self._sf() as session:
            row = await session.scalar(
                select(OrganizationInvitationRow).where(
                    OrganizationInvitationRow.org_id == org_id,
                    OrganizationInvitationRow.invite_id == invite_id,
                )
            )
            if row is not None and row.status == "pending":
                row.status = "revoked"
                await session.commit()

    async def accept_invitation(
        self,
        *,
        token_hash: str,
        issuer: str,
        external_subject: str,
        email: str | None,
        display_name: str | None,
        now: datetime | None = None,
    ) -> OrganizationMember:
        ts = now or datetime.now(UTC)
        async with self._sf() as session:
            row = (
                await session.execute(
                    select(OrganizationInvitationRow)
                    .where(OrganizationInvitationRow.token_hash == token_hash)
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if row is None:
                raise DomainError(
                    code=ErrorCode.NOT_FOUND,
                    message="Invitation token was not found.",
                    http_status=404,
                )
            if row.status != "pending":
                raise DomainError(
                    code=ErrorCode.FORBIDDEN,
                    message=f"Invitation is no longer active (status: {row.status}).",
                    http_status=403,
                )
            exp = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=UTC)
            if exp <= ts:
                row.status = "expired"
                await session.commit()
                raise DomainError(
                    code=ErrorCode.FORBIDDEN,
                    message="Invitation has expired.",
                    http_status=410,
                )
            _require_invited_email(row.email, email)
            row.status = "accepted"
            row.accepted_at = ts
            row.accepted_by_subject = external_subject

            existing = await session.scalar(
                select(OrganizationMemberRow).where(
                    OrganizationMemberRow.org_id == row.org_id,
                    OrganizationMemberRow.issuer == issuer,
                    OrganizationMemberRow.external_subject == external_subject,
                )
            )
            if existing is None:
                existing = OrganizationMemberRow(
                    org_id=row.org_id,
                    issuer=issuer,
                    external_subject=external_subject,
                    email=email or row.email,
                    display_name=display_name,
                    role=row.role,
                    status="active",
                    joined_at=ts,
                    invited_by=row.invited_by,
                )
                session.add(existing)
            else:
                # Accepting an invitation never demotes an existing member (e.g. the sole owner).
                existing.role = _higher_role(existing.role, row.role)
                existing.status = "active"
            await session.commit()
            return _row_to_member(existing)

    async def upsert_organization_group(self, group: OrganizationGroup) -> OrganizationGroup:
        async with self._sf() as session:
            row = await session.get(OrganizationGroupRow, group.group_id)
            if row is None:
                row = OrganizationGroupRow(
                    group_id=group.group_id,
                    org_id=group.org_id,
                    name=group.name,
                    allowed_broker_ids=list(group.allowed_broker_ids),
                    allowed_tenants=list(group.allowed_tenants),
                )
                session.add(row)
            else:
                row.name = group.name
                row.allowed_broker_ids = list(group.allowed_broker_ids)
                row.allowed_tenants = list(group.allowed_tenants)
            await session.commit()
            return OrganizationGroup(
                group_id=row.group_id,
                org_id=row.org_id,
                name=row.name,
                allowed_broker_ids=tuple(row.allowed_broker_ids),
                allowed_tenants=tuple(row.allowed_tenants),
            )

    async def list_organization_groups(self, org_id: str) -> list[OrganizationGroup]:
        async with self._sf() as session:
            stmt = (
                select(OrganizationGroupRow)
                .where(OrganizationGroupRow.org_id == org_id)
                .order_by(OrganizationGroupRow.name.asc())
            )
            rows = (await session.scalars(stmt)).all()
            return [
                OrganizationGroup(
                    group_id=r.group_id,
                    org_id=r.org_id,
                    name=r.name,
                    allowed_broker_ids=tuple(r.allowed_broker_ids),
                    allowed_tenants=tuple(r.allowed_tenants),
                )
                for r in rows
            ]

    async def list_user_groups_for_org(
        self, *, org_id: str, issuer: str, external_subject: str
    ) -> list[OrganizationGroup]:
        async with self._sf() as session:
            stmt = (
                select(OrganizationGroupRow)
                .join(
                    OrganizationGroupMemberRow,
                    OrganizationGroupRow.group_id == OrganizationGroupMemberRow.group_id,
                )
                .where(
                    OrganizationGroupRow.org_id == org_id,
                    OrganizationGroupMemberRow.issuer == issuer,
                    OrganizationGroupMemberRow.external_subject == external_subject,
                )
            )
            rows = (await session.scalars(stmt)).all()
            return [
                OrganizationGroup(
                    group_id=r.group_id,
                    org_id=r.org_id,
                    name=r.name,
                    allowed_broker_ids=tuple(r.allowed_broker_ids),
                    allowed_tenants=tuple(r.allowed_tenants),
                )
                for r in rows
            ]

    async def get_default_workspace_for_user(
        self, *, issuer: str, external_subject: str
    ) -> str | None:
        async with self._sf() as session:
            stmt = select(AccountIdentityRow.installation_id).where(
                AccountIdentityRow.issuer == issuer,
                AccountIdentityRow.external_subject == external_subject,
            )
            return await session.scalar(stmt)

    async def set_default_workspace_for_user(
        self, *, issuer: str, external_subject: str, installation_id: str
    ) -> None:
        async with self._sf() as session:
            row = await session.scalar(
                select(AccountIdentityRow).where(
                    AccountIdentityRow.issuer == issuer,
                    AccountIdentityRow.external_subject == external_subject,
                )
            )
            if row is None:
                session.add(
                    AccountIdentityRow(
                        issuer=issuer,
                        external_subject=external_subject,
                        installation_id=installation_id,
                        roles=[],
                    )
                )
            else:
                row.installation_id = installation_id
            await session.commit()

    async def count_monthly_audit_calls(self, *, org_id: str, since: datetime) -> int:
        async with self._sf() as session:
            ws_ids = (
                await session.scalars(
                    select(InstallationRow.installation_id).where(
                        InstallationRow.organization_id == org_id
                    )
                )
            ).all()
            if not ws_ids:
                return 0
            stmt = select(func.count(AuditEventRow.id)).where(
                AuditEventRow.installation_id.in_(list(ws_ids)),
                AuditEventRow.occurred_at >= since,
            )
            return int((await session.execute(stmt)).scalar_one() or 0)


class InMemoryRepository(RepositoryPort):
    """Deterministic in-memory repository for unit and contract tests (not for production)."""

    def __init__(self) -> None:
        self.organizations: dict[str, Organization] = {}
        self.org_members: dict[tuple[str, str, str], OrganizationMember] = {}
        self.org_invitations: dict[str, OrganizationInvitation] = {}
        self.org_groups: dict[str, OrganizationGroup] = {}
        self.org_group_members: set[tuple[str, str, str]] = set()
        self.default_workspaces: dict[tuple[str, str], str] = {}
        self.installations: dict[str, Installation] = {}
        self.brokers: dict[tuple[str, str], BrokerProfile] = {}
        self.iot_agents: dict[tuple[str, str], IoTAgentProfile] = {}
        self.device_mappings: dict[tuple[str, str, str, str], DeviceEntityMapping] = {}
        self.snapshots: dict[tuple[str, str], SubscriptionSnapshot] = {}
        self.webhooks: dict[str, dict[str, Any]] = {}
        self.audits: list[AuditRecord] = []
        self.usage_outbox: dict[str, UsageOutboxRecord] = {}
        self.broker_events: list[BrokerNotificationEvent] = []
        self.approvals: dict[tuple[str, str], WriteApprovalRequest] = {}
        self._quota_locks: dict[str, asyncio.Lock] = {}

    @asynccontextmanager
    async def quota_lock(self, scope: str) -> AsyncIterator[None]:
        async with self._quota_locks.setdefault(scope, asyncio.Lock()):
            yield

    async def get_installation(self, installation_id: str) -> Installation | None:
        return self.installations.get(installation_id)

    async def update_installation_permissions(
        self, installation_id: str, permissions: InstallationPermissions
    ) -> InstallationPermissions:
        cur = self.installations.get(installation_id)
        if cur is None:
            org_id = f"org-{installation_id}"
            self.organizations.setdefault(
                org_id,
                Organization(
                    org_id=org_id,
                    slug=org_id.lower(),
                    display_name="Default Installation",
                    owner_subject="system-owner",
                ),
            )
            self.installations[installation_id] = Installation(
                installation_id=installation_id,
                display_name="Default Installation",
                permissions=permissions,
                organization_id=org_id,
            )
        else:
            self.installations[installation_id] = Installation(
                installation_id=cur.installation_id,
                display_name=cur.display_name,
                owner_subject=cur.owner_subject,
                marketplace_enforced=cur.marketplace_enforced,
                permissions=permissions,
                organization_id=cur.organization_id,
                slug=cur.slug,
                environment=cur.environment,
                abac_rules_json=cur.abac_rules_json,
            )
        return permissions

    async def list_brokers(self, installation_id: str) -> list[BrokerProfile]:
        return sorted(
            [b for (inst, _), b in self.brokers.items() if inst == installation_id],
            key=lambda b: b.broker_id,
        )

    async def get_broker(self, installation_id: str, broker_id: str) -> BrokerProfile | None:
        return self.brokers.get((installation_id, broker_id))

    async def upsert_broker(self, profile: BrokerProfile) -> BrokerProfile:
        self.brokers[(profile.installation_id, profile.broker_id)] = profile
        return profile

    async def get_subscription_snapshot(
        self,
        *,
        issuer: str,
        external_subject: str,
    ) -> SubscriptionSnapshot | None:
        return self.snapshots.get((issuer, external_subject))

    async def upsert_subscription_snapshot(
        self,
        *,
        issuer: str,
        snapshot: SubscriptionSnapshot,
    ) -> None:
        current = self.snapshots.get((issuer, snapshot.subject_id))
        if current is not None and _as_utc(snapshot.as_of) < _as_utc(current.as_of):
            return
        self.snapshots[(issuer, snapshot.subject_id)] = snapshot

    async def record_webhook_event_if_new(
        self,
        *,
        event_id: str,
        event_type: str,
        payload_hash: str,
    ) -> bool:
        if event_id in self.webhooks and self.webhooks[event_id].get("status") != "failed":
            return False
        self.webhooks[event_id] = {
            "event_type": event_type,
            "payload_hash": payload_hash,
            "status": "received",
        }
        return True

    async def mark_webhook_status(
        self,
        *,
        event_id: str,
        status: str,
        failure_code: str | None = None,
    ) -> None:
        if event_id in self.webhooks:
            self.webhooks[event_id]["status"] = status
            self.webhooks[event_id]["failure_code"] = failure_code

    async def append_audit(self, record: AuditRecord) -> None:
        self.audits.append(record)

    async def list_audit_events(
        self,
        installation_id: str,
        *,
        limit: int = 50,
    ) -> list[AuditRecord]:
        matching = [a for a in self.audits if a.installation_id == installation_id]
        return list(reversed(matching))[:limit]

    async def enqueue_usage_event(self, record: UsageOutboxRecord) -> None:
        self.usage_outbox.setdefault(record.identifier, record)

    async def list_pending_usage_events(
        self, *, limit: int = 100, subject_id: str | None = None
    ) -> list[UsageOutboxRecord]:
        pending = [
            r
            for r in self.usage_outbox.values()
            if r.sent_at is None and (subject_id is None or r.subject_id == subject_id)
        ]
        pending.sort(key=lambda r: r.created_at)
        return pending[: max(1, min(limit, 1000))]

    async def mark_usage_events_sent(self, *, identifiers: list[str], sent_at: datetime) -> None:
        for ident in identifiers:
            if ident in self.usage_outbox:
                cur = self.usage_outbox[ident]
                self.usage_outbox[ident] = UsageOutboxRecord(
                    identifier=cur.identifier,
                    subject_id=cur.subject_id,
                    quantity=cur.quantity,
                    unit=cur.unit,
                    created_at=cur.created_at,
                    sent_at=sent_at,
                    attempt_count=cur.attempt_count,
                    last_error_code=None,
                )

    async def record_usage_dispatch_error(self, *, identifiers: list[str], error_code: str) -> None:
        for ident in identifiers:
            if ident in self.usage_outbox:
                cur = self.usage_outbox[ident]
                self.usage_outbox[ident] = UsageOutboxRecord(
                    identifier=cur.identifier,
                    subject_id=cur.subject_id,
                    quantity=cur.quantity,
                    unit=cur.unit,
                    created_at=cur.created_at,
                    sent_at=cur.sent_at,
                    attempt_count=cur.attempt_count + 1,
                    last_error_code=error_code[:64],
                )

    async def get_usage_summary(self, *, subject_id: str) -> dict[str, int]:
        matching = [r for r in self.usage_outbox.values() if r.subject_id == subject_id]
        sent = sum(1 for r in matching if r.sent_at is not None)
        return {
            "pending_count": len(matching) - sent,
            "sent_count": sent,
            "total_quantity": sum(r.quantity for r in matching),
        }

    async def append_broker_event(self, event: BrokerNotificationEvent) -> None:
        self.broker_events.append(event)
        if len(self.broker_events) > 500:
            self.broker_events = self.broker_events[-500:]

    async def list_broker_events(
        self,
        installation_id: str,
        *,
        broker_id: str | None = None,
        tenant: str | None = None,
        subscription_id: str | None = None,
        limit: int = 20,
    ) -> list[BrokerNotificationEvent]:
        capped = max(1, min(limit, 100))
        results: list[BrokerNotificationEvent] = []
        for ev in reversed(self.broker_events):
            if ev.installation_id != installation_id:
                continue
            if broker_id is not None and ev.broker_id != broker_id:
                continue
            if tenant is not None and ev.tenant != tenant:
                continue
            if subscription_id is not None and ev.subscription_id != subscription_id:
                continue
            results.append(ev)
            if len(results) >= capped:
                break
        return results

    async def create_write_approval(self, request: WriteApprovalRequest) -> WriteApprovalRequest:
        self.approvals[(request.installation_id, request.approval_id)] = request
        return request

    async def get_write_approval(
        self, installation_id: str, approval_id: str
    ) -> WriteApprovalRequest | None:
        return self.approvals.get((installation_id, approval_id))

    async def list_write_approvals(
        self,
        installation_id: str,
        *,
        status: ApprovalStatus | None = None,
        limit: int = 50,
    ) -> list[WriteApprovalRequest]:
        capped = max(1, min(limit, 100))
        items = [
            req
            for (inst, _), req in self.approvals.items()
            if inst == installation_id and (status is None or req.status == status)
        ]
        items.sort(key=lambda r: r.created_at, reverse=True)
        return items[:capped]

    async def decide_write_approval(
        self,
        installation_id: str,
        *,
        approval_id: str,
        approver_subject: str,
        approve: bool,
        decision_note: str | None = None,
        require_distinct_approver: bool = False,
    ) -> WriteApprovalRequest:
        from dataclasses import replace

        now = datetime.now(UTC)
        key = (installation_id, approval_id)
        cur = self.approvals.get(key)
        if cur is None:
            raise DomainError(
                code=ErrorCode.NOT_FOUND,
                message=f"Approval request '{approval_id}' not found.",
                http_status=404,
            )
        if cur.status != ApprovalStatus.PENDING:
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message=f"Approval request '{approval_id}' is already '{cur.status.value}'.",
                http_status=409,
            )
        if cur.expires_at <= now:
            self.approvals[key] = replace(cur, status=ApprovalStatus.EXPIRED)
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message=f"Approval request '{approval_id}' has expired.",
                http_status=410,
            )
        _assert_not_self_approval(
            requester_subject=cur.requester_subject,
            approver_subject=approver_subject,
            approve=approve,
            require_distinct_approver=require_distinct_approver,
        )
        updated = replace(
            cur,
            status=ApprovalStatus.APPROVED if approve else ApprovalStatus.REJECTED,
            approver_subject=approver_subject,
            approved_at=now,
            decision_note=decision_note[:500] if decision_note else None,
        )
        self.approvals[key] = updated
        return updated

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
    ) -> WriteApprovalRequest:
        from dataclasses import replace

        now = datetime.now(UTC)
        key = (installation_id, approval_id)
        cur = self.approvals.get(key)
        if (
            cur is not None
            and cur.expires_at <= now
            and cur.status
            in (
                ApprovalStatus.PENDING,
                ApprovalStatus.APPROVED,
            )
        ):
            cur = replace(cur, status=ApprovalStatus.EXPIRED)
            self.approvals[key] = cur
        _assert_approval_consumable(
            cur,
            now=now,
            requester_subject=requester_subject,
            broker_id=broker_id,
            tenant=tenant,
            operation_type=operation_type,
            target_id=target_id,
            payload_sha256=payload_sha256,
        )
        assert cur is not None
        consumed = replace(cur, status=ApprovalStatus.CONSUMED, consumed_at=now)
        self.approvals[key] = consumed
        return consumed

    async def list_iot_agents(self, installation_id: str) -> list[IoTAgentProfile]:
        return sorted(
            [a for (inst, _), a in self.iot_agents.items() if inst == installation_id],
            key=lambda a: a.agent_id,
        )

    async def get_iot_agent(self, installation_id: str, agent_id: str) -> IoTAgentProfile | None:
        return self.iot_agents.get((installation_id, agent_id))

    async def upsert_iot_agent(self, profile: IoTAgentProfile) -> IoTAgentProfile:
        self.iot_agents[(profile.installation_id, profile.agent_id)] = profile
        return profile

    async def upsert_device_mapping(self, mapping: DeviceEntityMapping) -> DeviceEntityMapping:
        key = (mapping.installation_id, mapping.agent_id, mapping.device_id, mapping.entity_id)
        self.device_mappings[key] = mapping
        return mapping

    async def list_device_mappings(
        self,
        installation_id: str,
        *,
        agent_id: str | None = None,
        asset_id: str | None = None,
        entity_id: str | None = None,
        limit: int = 100,
    ) -> list[DeviceEntityMapping]:
        capped = max(1, min(limit, 500))
        items = [
            m
            for (inst, _, _, _), m in self.device_mappings.items()
            if inst == installation_id
            and (agent_id is None or m.agent_id == agent_id)
            and (asset_id is None or m.asset_id == asset_id)
            and (entity_id is None or m.entity_id == entity_id)
        ]
        items.sort(key=lambda m: (m.agent_id, m.device_id))
        return items[:capped]

    async def get_organization(self, org_id: str) -> Organization | None:
        return self.organizations.get(org_id)

    async def upsert_organization(self, org: Organization) -> Organization:
        saved = Organization(
            org_id=org.org_id,
            slug=org.slug,
            display_name=org.display_name,
            owner_subject=org.owner_subject,
            billing_subject_id=org.billing_subject_id,
            require_distinct_approver=org.require_distinct_approver,
            audit_retention_days=org.audit_retention_days,
            created_at=org.created_at or datetime.now(UTC),
        )
        self.organizations[saved.org_id] = saved
        return saved

    async def list_organizations_for_user(
        self, *, issuer: str, external_subject: str
    ) -> list[tuple[Organization, OrganizationMember]]:
        items: list[tuple[Organization, OrganizationMember]] = []
        for (oid, m_issuer, m_sub), member in self.org_members.items():
            if m_issuer == issuer and m_sub == external_subject and member.status == "active":
                org = self.organizations.get(oid)
                if org is not None:
                    items.append((org, member))
        return items

    async def count_organizations_for_billing_subject(self, billing_subject_id: str) -> int:
        return sum(
            1 for o in self.organizations.values() if o.billing_subject_id == billing_subject_id
        )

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
    ) -> Installation:
        if org_id not in self.organizations:
            raise DomainError(
                code=ErrorCode.NOT_FOUND,
                message=f"Organization '{org_id}' not found.",
                http_status=404,
            )
        if installation_id in self.installations:
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message=f"Workspace '{installation_id}' already exists.",
                http_status=409,
            )
        inst = Installation(
            installation_id=installation_id,
            display_name=display_name,
            owner_subject=owner_subject,
            marketplace_enforced=marketplace_enforced,
            permissions=InstallationPermissions(),
            organization_id=org_id,
            slug=slug,
            environment=environment,
        )
        self.installations[installation_id] = inst
        return inst

    async def list_workspaces(self, org_id: str) -> list[Installation]:
        return [ws for ws in self.installations.values() if ws.organization_id == org_id]

    async def update_workspace_abac_rules(
        self, installation_id: str, rules: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        from dataclasses import replace

        cur = self.installations.get(installation_id)
        if cur is None:
            raise DomainError(
                code=ErrorCode.NOT_FOUND,
                message=f"Workspace '{installation_id}' not found.",
                http_status=404,
            )
        self.installations[installation_id] = replace(cur, abac_rules_json=list(rules))
        return list(rules)

    async def get_organization_member(
        self, *, org_id: str, issuer: str, external_subject: str
    ) -> OrganizationMember | None:
        return self.org_members.get((org_id, issuer, external_subject))

    async def upsert_organization_member(self, member: OrganizationMember) -> OrganizationMember:
        saved = OrganizationMember(
            org_id=member.org_id,
            issuer=member.issuer,
            external_subject=member.external_subject,
            role=member.role,
            email=member.email,
            display_name=member.display_name,
            status=member.status,
            joined_at=member.joined_at or datetime.now(UTC),
            invited_by=member.invited_by,
        )
        self.org_members[(saved.org_id, saved.issuer, saved.external_subject)] = saved
        return saved

    async def list_organization_members(self, org_id: str) -> list[OrganizationMember]:
        return [m for (oid, _, _), m in self.org_members.items() if oid == org_id]

    def _inmem_ensure_not_last_owner(self, *, org_id: str, target_subject: str) -> None:
        owners = [
            m
            for (oid, _, _), m in self.org_members.items()
            if oid == org_id and m.role == OrgRole.OWNER and m.status == "active"
        ]
        if len(owners) <= 1 and any(o.external_subject == target_subject for o in owners):
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message="Cannot demote or remove the sole remaining organization owner.",
                http_status=409,
            )

    async def update_member_role(
        self, *, org_id: str, issuer: str, external_subject: str, role: OrgRole
    ) -> OrganizationMember:
        from dataclasses import replace

        key = (org_id, issuer, external_subject)
        cur = self.org_members.get(key)
        if cur is None:
            raise DomainError(
                code=ErrorCode.NOT_FOUND,
                message="Organization member not found.",
                http_status=404,
            )
        if cur.role == OrgRole.OWNER and role != OrgRole.OWNER:
            self._inmem_ensure_not_last_owner(org_id=org_id, target_subject=external_subject)
        updated = replace(cur, role=role)
        self.org_members[key] = updated
        return updated

    async def remove_organization_member(
        self, *, org_id: str, issuer: str, external_subject: str
    ) -> None:
        self._inmem_ensure_not_last_owner(org_id=org_id, target_subject=external_subject)
        self.org_members.pop((org_id, issuer, external_subject), None)

    async def create_invitation(self, invitation: OrganizationInvitation) -> OrganizationInvitation:
        now = invitation.created_at or datetime.now(UTC)
        saved = OrganizationInvitation(
            invite_id=invitation.invite_id,
            org_id=invitation.org_id,
            email=invitation.email,
            role=invitation.role,
            token_hash=invitation.token_hash,
            invited_by=invitation.invited_by,
            status=invitation.status,
            expires_at=invitation.expires_at or (now + timedelta(days=7)),
            created_at=now,
        )
        self.org_invitations[saved.invite_id] = saved
        return saved

    async def list_invitations(self, org_id: str) -> list[OrganizationInvitation]:
        return [i for i in self.org_invitations.values() if i.org_id == org_id]

    async def revoke_invitation(self, *, org_id: str, invite_id: str) -> None:
        from dataclasses import replace

        cur = self.org_invitations.get(invite_id)
        if cur is not None and cur.org_id == org_id and cur.status == "pending":
            self.org_invitations[invite_id] = replace(cur, status="revoked")

    async def accept_invitation(
        self,
        *,
        token_hash: str,
        issuer: str,
        external_subject: str,
        email: str | None,
        display_name: str | None,
        now: datetime | None = None,
    ) -> OrganizationMember:
        from dataclasses import replace

        ts = now or datetime.now(UTC)
        target = next(
            (i for i in self.org_invitations.values() if i.token_hash == token_hash), None
        )
        if target is None:
            raise DomainError(
                code=ErrorCode.NOT_FOUND,
                message="Invitation token was not found.",
                http_status=404,
            )
        if target.status != "pending":
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message=f"Invitation is no longer active (status: {target.status}).",
                http_status=403,
            )
        if target.expires_at is not None and target.expires_at <= ts:
            self.org_invitations[target.invite_id] = replace(target, status="expired")
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message="Invitation has expired.",
                http_status=410,
            )
        _require_invited_email(target.email, email)
        self.org_invitations[target.invite_id] = replace(
            target, status="accepted", accepted_at=ts, accepted_by_subject=external_subject
        )
        current = await self.get_organization_member(
            org_id=target.org_id, issuer=issuer, external_subject=external_subject
        )
        role = (
            OrgRole(_higher_role(current.role.value, target.role.value))
            if current is not None
            else target.role
        )
        return await self.upsert_organization_member(
            OrganizationMember(
                org_id=target.org_id,
                issuer=issuer,
                external_subject=external_subject,
                role=role,
                email=email or target.email,
                display_name=display_name,
                status="active",
                joined_at=ts,
                invited_by=target.invited_by,
            )
        )

    async def upsert_organization_group(self, group: OrganizationGroup) -> OrganizationGroup:
        self.org_groups[group.group_id] = group
        return group

    async def list_organization_groups(self, org_id: str) -> list[OrganizationGroup]:
        return sorted(
            [g for g in self.org_groups.values() if g.org_id == org_id],
            key=lambda g: g.name,
        )

    async def list_user_groups_for_org(
        self, *, org_id: str, issuer: str, external_subject: str
    ) -> list[OrganizationGroup]:
        return [
            g
            for g in self.org_groups.values()
            if g.org_id == org_id
            and (
                (g.group_id, issuer, external_subject) in self.org_group_members
                or external_subject in g.member_subjects
            )
        ]

    async def get_default_workspace_for_user(
        self, *, issuer: str, external_subject: str
    ) -> str | None:
        return self.default_workspaces.get((issuer, external_subject))

    async def set_default_workspace_for_user(
        self, *, issuer: str, external_subject: str, installation_id: str
    ) -> None:
        self.default_workspaces[(issuer, external_subject)] = installation_id

    async def count_monthly_audit_calls(self, *, org_id: str, since: datetime) -> int:
        ws_ids = {
            ws.installation_id for ws in self.installations.values() if ws.organization_id == org_id
        }
        return sum(1 for a in self.audits if a.installation_id in ws_ids and a.occurred_at >= since)
