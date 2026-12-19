"""Application service orchestrating read-only NGSI-LD MCP & admin use cases."""

from __future__ import annotations

import hashlib
import secrets
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from contextbridge.domain import (
    ADMIN_ROLES,
    APPROVER_ROLES,
    BUSINESS_CONTACT_URL,
    DEFAULT_MAX_RESPONSE_BYTES,
    SCOPE_NGSI_READ,
    SCOPE_SDM_READ,
    AggregationMethod,
    ApprovalStatus,
    BrokerAuthMode,
    BrokerCapabilities,
    BrokerNotificationEvent,
    BrokerProfile,
    BrokerVendor,
    DeviceEntityMapping,
    DomainError,
    EntitlementOutcome,
    EntityPatchCommand,
    EntityQuery,
    EntityResultPage,
    EntityWriteCommand,
    ErrorCode,
    FilterOperator,
    Installation,
    InstallationPermissions,
    IoTAgentProfile,
    Organization,
    OrganizationGroup,
    OrganizationInvitation,
    OrganizationMember,
    OrgRole,
    PlanQuotaSpec,
    PlanTier,
    Principal,
    ProjectionFormat,
    RegisteredDevice,
    SemanticFilterClause,
    SubscriptionCreateCommand,
    SubscriptionSnapshot,
    TemporalEntityQuery,
    TemporalRelation,
    TenantBoundedQueryCache,
    WriteApprovalRequest,
    authorize_broker_read,
    authorize_broker_write,
    authorize_iot_agent_read,
    build_semantic_query_assistance,
    check_feature_entitlement,
    check_quota_entitlement,
    classify_hierarchy_tier,
    compute_query_cache_key,
    compute_write_payload_hash,
    edition_for_tier,
    extract_entity_provenance,
    extract_entity_relationships,
    get_plan_spec,
    plan_from_entity_query,
    plan_temporal_query,
    require_any_role,
    require_scope,
)
from contextbridge.infrastructure.telemetry import METRICS, current_trace_id_hex, traced_span
from contextbridge.ports import (
    AuditPort,
    AuditRecord,
    BrokerCredentials,
    BrokerPort,
    IoTAgentPort,
    RepositoryPort,
    SecretStorePort,
    SmartDataModelsPort,
)


class ContextBridgeService:
    """Deterministic application layer enforcing authorization, tenant isolation,
    capability checks, and redacted audit emission across all broker operations.
    """

    def __init__(
        self,
        *,
        repository: RepositoryPort,
        secret_store: SecretStorePort,
        sdm_port: SmartDataModelsPort,
        audit: AuditPort,
        adapters: dict[BrokerVendor, BrokerPort],
        iot_agent_adapter: IoTAgentPort | None = None,
        query_cache: TenantBoundedQueryCache | None = None,
    ) -> None:
        self._repo = repository
        self._secrets = secret_store
        self._sdm = sdm_port
        self._audit = audit
        self._adapters = adapters
        self._iot_agent = iot_agent_adapter
        self._query_cache = query_cache or TenantBoundedQueryCache()

    def _resolve_tier(
        self, snapshot: SubscriptionSnapshot | None, *, marketplace_enforced: bool
    ) -> PlanTier:
        # The Community Edition has a single plan; Business tiers are not part of this codebase.
        return PlanTier.COMMUNITY

    async def get_permissions(self, installation_id: str) -> InstallationPermissions:
        installation = await self._repo.get_installation(installation_id)
        return installation.permissions if installation else InstallationPermissions()

    async def update_installation_permissions(
        self,
        *,
        principal: Principal,
        permissions: InstallationPermissions,
    ) -> InstallationPermissions:
        started = time.monotonic()
        require_any_role(principal, ADMIN_ROLES, action_label="update installation permissions")
        saved = await self._repo.update_installation_permissions(
            principal.installation_id, permissions
        )
        await self._emit_audit(
            principal=principal,
            action="update_installation_permissions",
            broker_id=None,
            tenant=None,
            decision="ALLOW",
            error_code=None,
            started=started,
            metadata={"is_read_only": saved.is_read_only},
        )
        return saved

    async def update_broker_permissions(
        self,
        *,
        principal: Principal,
        broker_id: str,
        enabled: bool | None = None,
        allow_writes: bool | None = None,
        allow_deletes: bool | None = None,
        allow_subscription_writes: bool | None = None,
        allow_temporal: bool | None = None,
    ) -> BrokerProfile:
        started = time.monotonic()
        require_any_role(principal, ADMIN_ROLES, action_label="update broker permissions")
        existing = await self._repo.get_broker(principal.installation_id, broker_id)
        if existing is None:
            raise DomainError(
                code=ErrorCode.BROKER_NOT_FOUND,
                message=f"Broker '{broker_id}' was not found in this installation.",
                http_status=404,
            )
        updated = replace(
            existing,
            allow_writes=existing.allow_writes if allow_writes is None else allow_writes,
            allow_deletes=existing.allow_deletes if allow_deletes is None else allow_deletes,
            allow_subscription_writes=(
                existing.allow_subscription_writes
                if allow_subscription_writes is None
                else allow_subscription_writes
            ),
            allow_temporal=existing.allow_temporal if allow_temporal is None else allow_temporal,
            enabled=existing.enabled if enabled is None else enabled,
        )
        saved = await self._repo.upsert_broker(updated)
        await self._emit_audit(
            principal=principal,
            action="update_broker_permissions",
            broker_id=broker_id,
            tenant=None,
            decision="ALLOW",
            error_code=None,
            started=started,
            metadata={
                "enabled": saved.enabled,
                "allow_writes": saved.allow_writes,
                "allow_deletes": saved.allow_deletes,
                "allow_subscription_writes": saved.allow_subscription_writes,
                "allow_temporal": saved.allow_temporal,
            },
        )
        return saved

    async def _resolve_org_entitlement(
        self,
        *,
        installation_id: str,
        issuer: str,
        fallback_subject: str,
    ) -> tuple[
        Installation | None,
        Organization | None,
        str,
        SubscriptionSnapshot | None,
        PlanTier,
    ]:
        installation = await self._repo.get_installation(installation_id)
        org = (
            await self._repo.get_organization(installation.organization_id)
            if installation is not None
            else None
        )
        billing_subject = (
            (org.billing_subject_id or org.owner_subject)
            if org is not None
            else (
                installation.owner_subject
                if installation is not None and installation.owner_subject
                else fallback_subject
            )
        )
        marketplace_enforced = installation.marketplace_enforced if installation else False
        snapshot: SubscriptionSnapshot | None = None
        if marketplace_enforced:
            snapshot = await self._repo.get_subscription_snapshot(
                issuer=issuer,
                external_subject=billing_subject,
            )
        tier = self._resolve_tier(snapshot, marketplace_enforced=marketplace_enforced)
        return installation, org, billing_subject, snapshot, tier

    @staticmethod
    def _enforce_feature(tier: PlanTier, feature: str) -> None:
        outcome = check_feature_entitlement(tier, feature)
        if outcome != EntitlementOutcome.ALLOWED:
            community = tier == PlanTier.COMMUNITY
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message=(
                    f"Feature '{feature}' is part of the Business edition. Get a license or a "
                    f"Sensifai-hosted plan at {BUSINESS_CONTACT_URL}."
                    if community
                    else f"Feature '{feature}' requires a higher Sensifai plan "
                    f"(current tier: {tier.value})."
                ),
                http_status=403,
                details={
                    "entitlement_outcome": outcome.value,
                    "plan_tier": tier.value,
                    "edition": edition_for_tier(tier).value,
                    "upgrade_url": BUSINESS_CONTACT_URL,
                },
            )

    @staticmethod
    def _enforce_quota(tier: PlanTier, resource: str, current_count: int) -> None:
        outcome = check_quota_entitlement(tier, resource, current_count)
        if outcome != EntitlementOutcome.ALLOWED:
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message=(
                    f"Plan quota reached for '{resource}' on tier '{tier.value}'."
                    + (
                        f" The Business edition lifts this limit: {BUSINESS_CONTACT_URL}"
                        if tier == PlanTier.COMMUNITY
                        else ""
                    )
                ),
                http_status=403,
                details={
                    "upgrade_url": BUSINESS_CONTACT_URL,
                    "entitlement_outcome": outcome.value,
                    "plan_tier": tier.value,
                    "resource": resource,
                    "current_count": current_count,
                },
            )

    async def _require_org_membership(
        self,
        *,
        principal: Principal,
        org_id: str,
        allowed_roles: frozenset[OrgRole] | None = None,
    ) -> tuple[Organization, OrganizationMember]:
        org = await self._repo.get_organization(org_id)
        if org is None:
            raise DomainError(
                code=ErrorCode.NOT_FOUND,
                message=f"Organization '{org_id}' was not found.",
                http_status=404,
            )
        member = await self._repo.get_organization_member(
            org_id=org_id,
            issuer=principal.issuer,
            external_subject=principal.subject,
        )
        if member is None or member.status != "active":
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message="You are not an active member of this organization.",
                http_status=403,
            )
        if allowed_roles is not None and member.role not in allowed_roles:
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message=(
                    f"Role '{member.role.value}' is not authorized for this organization action."
                ),
                http_status=403,
            )
        return org, member

    async def _enforce_group_scope(
        self,
        *,
        principal: Principal,
        broker_id: str,
        tenant: str | None,
    ) -> None:
        inst = await self._repo.get_installation(principal.installation_id)
        if inst is None or broker_id == "*":
            return
        groups = await self._repo.list_user_groups_for_org(
            org_id=inst.organization_id,
            issuer=principal.issuer,
            external_subject=principal.subject,
        )
        if not groups:
            return
        allowed_brokers = {bid for g in groups for bid in g.allowed_broker_ids}
        if allowed_brokers and broker_id not in allowed_brokers:
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message=f"Group scope restricts access to broker '{broker_id}'.",
                http_status=403,
            )
        allowed_tenants = {t for g in groups for t in g.allowed_tenants}
        if allowed_tenants and tenant is not None and tenant not in allowed_tenants:
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message=f"Group scope restricts access to tenant '{tenant}'.",
                http_status=403,
            )

    async def _evaluate_policy(
        self,
        *,
        principal: Principal,
        broker_id: str,
        tenant: str | None,
        action: str,
        entity_type: str | None = None,
        entity_id: str | None = None,
        attributes: tuple[str, ...] = (),
        geo_region: str | None = None,
    ) -> tuple[str, ...]:
        # Community Edition: organization group scopes restrict brokers and tenants. Attribute
        # redaction (ABAC) and external OPA/ODRL policies are Business Edition features.
        await self._enforce_group_scope(principal=principal, broker_id=broker_id, tenant=tenant)
        return ()

    @staticmethod
    def _redact_entity_attributes(
        entity: dict[str, Any], denied_attributes: tuple[str, ...]
    ) -> dict[str, Any]:
        if not denied_attributes:
            return dict(entity)
        denied_set = set(denied_attributes)
        return {
            k: v
            for k, v in entity.items()
            if k in ("id", "type", "@context") or k not in denied_set
        }

    async def _apply_entity_list_policy(
        self,
        entities: tuple[dict[str, Any], ...] | list[dict[str, Any]],
        *,
        principal: Principal,
        broker_id: str,
        tenant: str | None,
        action: str,
        pre_denied: tuple[str, ...] = (),
    ) -> list[dict[str, Any]]:
        return [self._redact_entity_attributes(dict(e), pre_denied) for e in entities]

    async def _resolve_context_with_policy(
        self,
        *,
        principal: Principal,
        broker_id: str,
        requested_tenant: str | None,
        required_scope: str | None = None,
        operation_kind: str = "read",
        is_write: bool = False,
        write_kind: str = "entity_write",
        confirm: bool = False,
        entity_type: str | None = None,
        entity_id: str | None = None,
        attributes: tuple[str, ...] = (),
        geo_region: str | None = None,
    ) -> tuple[BrokerProfile, BrokerPort, str | None, tuple[str, ...]]:
        with traced_span(
            "service.resolve_context",
            attributes={"action": operation_kind, "is_write": is_write},
        ):
            (
                installation,
                _org,
                _billing_subject,
                snapshot,
                tier,
            ) = await self._resolve_org_entitlement(
                installation_id=principal.installation_id,
                issuer=principal.issuer,
                fallback_subject=principal.subject,
            )
            marketplace_enforced = installation.marketplace_enforced if installation else False
            permissions = installation.permissions if installation else InstallationPermissions()

            broker = await self._repo.get_broker(principal.installation_id, broker_id)
            if broker is None:
                raise DomainError(
                    code=ErrorCode.BROKER_NOT_FOUND,
                    message=f"Broker '{broker_id}' was not found in this installation.",
                    http_status=404,
                )

            if operation_kind in ("temporal", "webhook_push"):
                self._enforce_feature(tier, operation_kind)

            if is_write:
                effective_tenant = authorize_broker_write(
                    principal=principal,
                    broker=broker,
                    requested_tenant=requested_tenant,
                    confirm=confirm,
                    permissions=permissions,
                    write_kind=write_kind,
                    snapshot=snapshot,
                    marketplace_enforced=marketplace_enforced,
                )
            else:
                effective_tenant = authorize_broker_read(
                    principal=principal,
                    broker=broker,
                    requested_tenant=requested_tenant,
                    required_scope=required_scope or SCOPE_NGSI_READ,
                    snapshot=snapshot,
                    marketplace_enforced=marketplace_enforced,
                    permissions=permissions,
                    operation_kind=operation_kind,
                )

            adapter = self._adapters.get(broker.vendor)
            if adapter is None:
                raise DomainError(
                    code=ErrorCode.CAPABILITY_UNSUPPORTED,
                    message=f"No adapter registered for broker vendor '{broker.vendor}'.",
                    http_status=501,
                )

            denied_attrs = await self._evaluate_policy(
                principal=principal,
                broker_id=broker.broker_id,
                tenant=effective_tenant,
                action=write_kind if is_write else operation_kind,
                entity_type=entity_type,
                entity_id=entity_id,
                attributes=attributes,
                geo_region=geo_region,
            )
            return broker, adapter, effective_tenant, denied_attrs

    async def _resolve_context(
        self,
        *,
        principal: Principal,
        broker_id: str,
        requested_tenant: str | None,
        required_scope: str | None = None,
        operation_kind: str = "read",
        is_write: bool = False,
        write_kind: str = "entity_write",
        confirm: bool = False,
        entity_type: str | None = None,
        entity_id: str | None = None,
        attributes: tuple[str, ...] = (),
        geo_region: str | None = None,
    ) -> tuple[BrokerProfile, BrokerPort, str | None]:
        broker, adapter, effective_tenant, _ = await self._resolve_context_with_policy(
            principal=principal,
            broker_id=broker_id,
            requested_tenant=requested_tenant,
            required_scope=required_scope,
            operation_kind=operation_kind,
            is_write=is_write,
            write_kind=write_kind,
            confirm=confirm,
            entity_type=entity_type,
            entity_id=entity_id,
            attributes=attributes,
            geo_region=geo_region,
        )
        return broker, adapter, effective_tenant

    async def _emit_audit(
        self,
        *,
        principal: Principal,
        action: str,
        broker_id: str | None,
        tenant: str | None,
        decision: str,
        error_code: str | None,
        started: float,
        trace_id: str | None = None,
        request_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        latency_ms = max(0, int((time.monotonic() - started) * 1000))
        resolved_trace_id = trace_id or current_trace_id_hex()
        METRICS.record_mcp_request(
            action=action,
            decision=decision,
            error_code=error_code,
            duration_ms=float(latency_ms),
        )
        record = AuditRecord(
            occurred_at=datetime.now(UTC),
            installation_id=principal.installation_id,
            subject=principal.subject,
            client_id=principal.client_id,
            action=action,
            broker_id=broker_id,
            tenant=tenant,
            decision=decision,
            error_code=error_code,
            latency_ms=latency_ms,
            trace_id=resolved_trace_id,
            request_id=request_id,
            metadata=metadata,
        )
        await self._audit.emit(record)
        await self._repo.append_audit(record)

    async def list_brokers(
        self,
        *,
        principal: Principal,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> list[BrokerProfile]:
        started = time.monotonic()
        try:
            require_scope(principal, SCOPE_NGSI_READ)
            await self._evaluate_policy(
                principal=principal,
                broker_id="*",
                tenant=None,
                action="discovery",
            )
            brokers = await self._repo.list_brokers(principal.installation_id)
            await self._emit_audit(
                principal=principal,
                action="list_brokers",
                broker_id=None,
                tenant=None,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"count": len(brokers)},
            )
            return brokers
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="list_brokers",
                broker_id=None,
                tenant=None,
                decision="DENY",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def get_broker_capabilities(
        self,
        *,
        principal: Principal,
        broker_id: str,
        refresh: bool = False,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> tuple[BrokerProfile, BrokerCapabilities]:
        started = time.monotonic()
        try:
            broker, adapter, _ = await self._resolve_context(
                principal=principal,
                broker_id=broker_id,
                requested_tenant=None,
            )
            if refresh or broker.last_probed_at is None:
                creds = await self._secrets.resolve_broker_credentials(broker)
                try:
                    caps, version = await adapter.probe_capabilities(broker, creds)
                except DomainError:
                    failed = replace(
                        broker,
                        last_probed_at=datetime.now(UTC),
                        last_probe_ok=False,
                    )
                    await self._repo.upsert_broker(failed)
                    raise
                broker = replace(
                    broker,
                    version=version or broker.version,
                    capabilities=caps,
                    last_probed_at=datetime.now(UTC),
                    last_probe_ok=True,
                )
                broker = await self._repo.upsert_broker(broker)
            await self._emit_audit(
                principal=principal,
                action="get_broker_capabilities",
                broker_id=broker_id,
                tenant=None,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            return broker, broker.capabilities
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="get_broker_capabilities",
                broker_id=broker_id,
                tenant=None,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def list_entity_types(
        self,
        *,
        principal: Principal,
        broker_id: str,
        tenant: str | None = None,
        keyword: str | None = None,
        limit: int = 50,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> list[dict[str, Any]]:
        started = time.monotonic()
        effective_tenant: str | None = None
        try:
            bounded_limit = max(1, min(limit, 100))
            broker, adapter, effective_tenant = await self._resolve_context(
                principal=principal,
                broker_id=broker_id,
                requested_tenant=tenant,
            )
            creds = await self._secrets.resolve_broker_credentials(broker)
            items = await adapter.list_types(
                broker,
                creds,
                tenant=effective_tenant,
                keyword=keyword,
                limit=bounded_limit,
            )
            await self._emit_audit(
                principal=principal,
                action="list_entity_types",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"count": len(items)},
            )
            return items
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="list_entity_types",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def get_entity_type_info(
        self,
        *,
        principal: Principal,
        broker_id: str,
        type_name: str,
        tenant: str | None = None,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        effective_tenant: str | None = None
        try:
            if not type_name.strip():
                raise DomainError(
                    code=ErrorCode.VALIDATION_FAILED,
                    message="type_name is required.",
                    http_status=400,
                )
            broker, adapter, effective_tenant = await self._resolve_context(
                principal=principal,
                broker_id=broker_id,
                requested_tenant=tenant,
                entity_type=type_name.strip(),
            )
            creds = await self._secrets.resolve_broker_credentials(broker)
            info = await adapter.get_type_info(
                broker, creds, type_name=type_name.strip(), tenant=effective_tenant
            )
            sdm_schema = self._sdm.get_bundled_model(type_name.strip())
            if sdm_schema is not None:
                info["smartDataModel"] = {
                    "model": sdm_schema["model"],
                    "domain": sdm_schema["domain"],
                    "schemaRef": sdm_schema["schemaRef"],
                    "description": sdm_schema["description"],
                }
            await self._emit_audit(
                principal=principal,
                action="get_entity_type_info",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            return info
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="get_entity_type_info",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def list_entity_attributes(
        self,
        *,
        principal: Principal,
        broker_id: str,
        tenant: str | None = None,
        keyword: str | None = None,
        limit: int = 50,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> list[dict[str, Any]]:
        started = time.monotonic()
        effective_tenant: str | None = None
        try:
            bounded_limit = max(1, min(limit, 100))
            broker, adapter, effective_tenant = await self._resolve_context(
                principal=principal,
                broker_id=broker_id,
                requested_tenant=tenant,
            )
            creds = await self._secrets.resolve_broker_credentials(broker)
            attrs = await adapter.list_attributes(
                broker, creds, tenant=effective_tenant, keyword=keyword, limit=bounded_limit
            )
            await self._emit_audit(
                principal=principal,
                action="list_entity_attributes",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"count": len(attrs)},
            )
            return attrs
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="list_entity_attributes",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def get_entity(
        self,
        *,
        principal: Principal,
        broker_id: str,
        entity_id: str,
        tenant: str | None = None,
        pick: tuple[str, ...] = (),
        omit: tuple[str, ...] = (),
        projection: str = "concise",
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        effective_tenant: str | None = None
        try:
            if not entity_id.strip():
                raise DomainError(
                    code=ErrorCode.VALIDATION_FAILED,
                    message="entity_id is required.",
                    http_status=400,
                )
            if pick and omit:
                raise DomainError(
                    code=ErrorCode.VALIDATION_FAILED,
                    message="pick and omit cannot be specified together.",
                    http_status=400,
                )
            (
                broker,
                adapter,
                effective_tenant,
                denied_attrs,
            ) = await self._resolve_context_with_policy(
                principal=principal,
                broker_id=broker_id,
                requested_tenant=tenant,
                entity_id=entity_id.strip(),
                attributes=pick,
            )
            self._sdm.validate_context_urls(
                broker.allowed_context_urls,
                broker_allowlist=broker.allowed_context_urls,
            )
            cache_key = compute_query_cache_key(
                installation_id=principal.installation_id,
                broker_id=broker.broker_id,
                effective_tenant=effective_tenant,
                operation="get_entity",
                params={
                    "entity_id": entity_id.strip(),
                    "pick": list(pick),
                    "omit": list(omit),
                    "projection": projection,
                },
            )
            cached = self._query_cache.get(cache_key)
            if isinstance(cached, dict):
                entity = dict(cached)
                cache_hit = True
            else:
                creds = await self._secrets.resolve_broker_credentials(broker)
                entity = await adapter.get_entity(
                    broker,
                    creds,
                    entity_id=entity_id.strip(),
                    tenant=effective_tenant,
                    pick=pick,
                    omit=omit,
                    projection=projection,
                )
                self._query_cache.set(
                    cache_key,
                    entity,
                    installation_id=principal.installation_id,
                    broker_id=broker.broker_id,
                    tenant=effective_tenant,
                )
                cache_hit = False
            post_denied = await self._evaluate_policy(
                principal=principal,
                broker_id=broker.broker_id,
                tenant=effective_tenant,
                action="read",
                entity_type=str(entity.get("type") or "") or None,
                entity_id=str(entity.get("id") or entity_id.strip()),
                attributes=tuple(k for k in entity if k not in ("id", "type", "@context")),
            )
            entity = self._redact_entity_attributes(
                entity, tuple(dict.fromkeys([*denied_attrs, *post_denied]))
            )
            await self._emit_audit(
                principal=principal,
                action="get_entity",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"cache_hit": cache_hit},
            )
            return entity
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="get_entity",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def query_entities(
        self,
        *,
        principal: Principal,
        query: EntityQuery,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> EntityResultPage:
        started = time.monotonic()
        effective_tenant: str | None = None
        try:
            (
                broker,
                adapter,
                effective_tenant,
                denied_attrs,
            ) = await self._resolve_context_with_policy(
                principal=principal,
                broker_id=query.broker_id,
                requested_tenant=query.tenant,
                operation_kind="read",
                entity_type=query.entity_type,
                attributes=query.pick,
            )
            if query.scope_q and not broker.capabilities.is_supported("scope_q"):
                raise DomainError(
                    code=ErrorCode.CAPABILITY_UNSUPPORTED,
                    message=(
                        f"Broker '{broker.broker_id}' ({broker.vendor}) does not support scopeQ."
                    ),
                    http_status=400,
                )
            if query.georel and not broker.capabilities.is_supported("geo_queries"):
                raise DomainError(
                    code=ErrorCode.CAPABILITY_UNSUPPORTED,
                    message=f"Broker '{broker.broker_id}' does not support geo queries.",
                    http_status=400,
                )
            self._sdm.validate_context_urls(
                broker.allowed_context_urls,
                broker_allowlist=broker.allowed_context_urls,
            )
            cache_key = compute_query_cache_key(
                installation_id=principal.installation_id,
                broker_id=broker.broker_id,
                effective_tenant=effective_tenant,
                operation="query_entities",
                params={
                    "entity_type": query.entity_type,
                    "id_pattern": query.id_pattern,
                    "q": query.q,
                    "georel": query.georel,
                    "geometry": query.geometry,
                    "coordinates": query.coordinates,
                    "scope_q": query.scope_q,
                    "pick": list(query.pick),
                    "omit": list(query.omit),
                    "projection": query.projection.value,
                    "limit": query.limit,
                    "offset": query.offset,
                },
            )
            cached_page = self._query_cache.get(cache_key)
            if isinstance(cached_page, EntityResultPage):
                page = cached_page
                cache_hit = True
            else:
                creds = await self._secrets.resolve_broker_credentials(broker)
                page = await adapter.query_entities(
                    broker,
                    creds,
                    query=query,
                    effective_tenant=effective_tenant,
                )
                self._query_cache.set(
                    cache_key,
                    page,
                    installation_id=principal.installation_id,
                    broker_id=broker.broker_id,
                    tenant=effective_tenant,
                )
                cache_hit = False
            if denied_attrs:
                filtered_entities = await self._apply_entity_list_policy(
                    page.entities,
                    principal=principal,
                    broker_id=broker.broker_id,
                    tenant=effective_tenant,
                    action="read",
                    pre_denied=denied_attrs,
                )
                page = replace(
                    page,
                    entities=tuple(filtered_entities),
                    returned_count=len(filtered_entities),
                )
            await self._emit_audit(
                principal=principal,
                action="query_entities",
                broker_id=query.broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={
                    "returned_count": page.returned_count,
                    "truncated": page.truncated,
                    "cache_hit": cache_hit,
                },
            )
            return page
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="query_entities",
                broker_id=query.broker_id,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def query_temporal_entities(
        self,
        *,
        principal: Principal,
        query: TemporalEntityQuery,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> EntityResultPage:
        started = time.monotonic()
        effective_tenant: str | None = None
        try:
            (
                broker,
                adapter,
                effective_tenant,
                denied_attrs,
            ) = await self._resolve_context_with_policy(
                principal=principal,
                broker_id=query.broker_id,
                requested_tenant=query.tenant,
                operation_kind="temporal",
                entity_type=query.entity_type,
                entity_id=query.entity_id,
                attributes=query.attrs,
            )
            if not broker.capabilities.is_supported("temporal_api"):
                raise DomainError(
                    code=ErrorCode.CAPABILITY_UNSUPPORTED,
                    message=(
                        f"Broker '{broker.broker_id}' ({broker.vendor}) does not support "
                        "the NGSI-LD Temporal API."
                    ),
                    http_status=400,
                )
            if query.scope_q and not broker.capabilities.is_supported("scope_q"):
                raise DomainError(
                    code=ErrorCode.CAPABILITY_UNSUPPORTED,
                    message=(
                        f"Broker '{broker.broker_id}' ({broker.vendor}) does not support scopeQ."
                    ),
                    http_status=400,
                )
            if query.georel and not broker.capabilities.is_supported("geo_queries"):
                raise DomainError(
                    code=ErrorCode.CAPABILITY_UNSUPPORTED,
                    message=f"Broker '{broker.broker_id}' does not support geo queries.",
                    http_status=400,
                )
            self._sdm.validate_context_urls(
                broker.allowed_context_urls,
                broker_allowlist=broker.allowed_context_urls,
            )
            creds = await self._secrets.resolve_broker_credentials(broker)
            page = await adapter.query_temporal_entities(
                broker,
                creds,
                query=query,
                effective_tenant=effective_tenant,
            )
            if denied_attrs:
                filtered_entities = await self._apply_entity_list_policy(
                    page.entities,
                    principal=principal,
                    broker_id=broker.broker_id,
                    tenant=effective_tenant,
                    action="temporal",
                    pre_denied=denied_attrs,
                )
                page = replace(
                    page,
                    entities=tuple(filtered_entities),
                    returned_count=len(filtered_entities),
                )
            await self._emit_audit(
                principal=principal,
                action="query_temporal_entities",
                broker_id=query.broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"returned_count": page.returned_count, "truncated": page.truncated},
            )
            return page
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="query_temporal_entities",
                broker_id=query.broker_id,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def list_subscriptions(
        self,
        *,
        principal: Principal,
        broker_id: str,
        tenant: str | None = None,
        limit: int = 20,
        offset: int = 0,
        max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> EntityResultPage:
        started = time.monotonic()
        effective_tenant: str | None = None
        try:
            bounded_limit = max(1, min(limit, 100))
            bounded_offset = max(0, offset)
            broker, adapter, effective_tenant = await self._resolve_context(
                principal=principal,
                broker_id=broker_id,
                requested_tenant=tenant,
                operation_kind="subscription_read",
            )
            if not broker.capabilities.is_supported("subscriptions_api"):
                raise DomainError(
                    code=ErrorCode.CAPABILITY_UNSUPPORTED,
                    message=(
                        f"Broker '{broker.broker_id}' ({broker.vendor}) does not expose "
                        "the NGSI-LD Subscriptions API."
                    ),
                    http_status=400,
                )
            creds = await self._secrets.resolve_broker_credentials(broker)
            page = await adapter.list_subscriptions(
                broker,
                creds,
                tenant=effective_tenant,
                limit=bounded_limit,
                offset=bounded_offset,
                max_response_bytes=max_response_bytes,
            )
            await self._emit_audit(
                principal=principal,
                action="list_subscriptions",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"returned_count": page.returned_count, "truncated": page.truncated},
            )
            return page
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="list_subscriptions",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def get_subscription(
        self,
        *,
        principal: Principal,
        broker_id: str,
        subscription_id: str,
        tenant: str | None = None,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        effective_tenant: str | None = None
        try:
            if not subscription_id.strip():
                raise DomainError(
                    code=ErrorCode.VALIDATION_FAILED,
                    message="subscription_id is required.",
                    http_status=400,
                )
            broker, adapter, effective_tenant = await self._resolve_context(
                principal=principal,
                broker_id=broker_id,
                requested_tenant=tenant,
                operation_kind="subscription_read",
            )
            if not broker.capabilities.is_supported("subscriptions_api"):
                raise DomainError(
                    code=ErrorCode.CAPABILITY_UNSUPPORTED,
                    message=(
                        f"Broker '{broker.broker_id}' ({broker.vendor}) does not expose "
                        "the NGSI-LD Subscriptions API."
                    ),
                    http_status=400,
                )
            creds = await self._secrets.resolve_broker_credentials(broker)
            sub = await adapter.get_subscription(
                broker,
                creds,
                subscription_id=subscription_id.strip(),
                tenant=effective_tenant,
            )
            await self._emit_audit(
                principal=principal,
                action="get_subscription",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            return sub
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="get_subscription",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def list_smart_data_models(
        self,
        *,
        principal: Principal,
        keyword: str | None = None,
    ) -> list[dict[str, Any]]:
        require_scope(principal, SCOPE_SDM_READ)
        return self._sdm.list_bundled_models(keyword=keyword)

    async def list_write_approvals(
        self,
        *,
        principal: Principal,
        status: ApprovalStatus | None = None,
        limit: int = 50,
    ) -> list[WriteApprovalRequest]:
        return await self._repo.list_write_approvals(
            principal.installation_id, status=status, limit=limit
        )

    async def decide_write_approval(
        self,
        *,
        principal: Principal,
        approval_id: str,
        approve: bool,
        decision_note: str | None = None,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> WriteApprovalRequest:
        started = time.monotonic()
        require_any_role(principal, APPROVER_ROLES, action_label="decide write approval requests")
        updated = await self._repo.decide_write_approval(
            principal.installation_id,
            approval_id=approval_id,
            approver_subject=principal.subject,
            approve=approve,
            decision_note=decision_note,
            # Community Edition: any approver may decide, including the requester. Requiring a
            # distinct second person ("four-eyes") is a Business Edition feature.
            require_distinct_approver=False,
        )
        await self._emit_audit(
            principal=principal,
            action="approve_write_approval" if approve else "reject_write_approval",
            broker_id=updated.broker_id,
            tenant=updated.tenant,
            decision="ALLOW",
            error_code=None,
            started=started,
            trace_id=trace_id,
            request_id=request_id,
            metadata={
                "approval_id": updated.approval_id,
                "operation_type": updated.operation_type,
                "target_id": updated.target_id,
                "requester_subject": updated.requester_subject,
            },
        )
        return updated

    async def _execute_write(
        self,
        *,
        principal: Principal,
        action: str,
        write_kind: str,
        broker_id: str,
        tenant: str | None,
        confirm: bool,
        target_id: str,
        payload_for_hash: dict[str, Any],
        approval_id: str | None = None,
        approval_ttl_seconds: int = 600,
        context_urls: tuple[str, ...] = (),
        entity_type: str | None = None,
        attributes: tuple[str, ...] = (),
        trace_id: str | None = None,
        request_id: str | None = None,
        fn: Callable[[BrokerProfile, BrokerPort, Any, str | None], Awaitable[dict[str, Any]]],
    ) -> dict[str, Any]:
        started = time.monotonic()
        effective_tenant: str | None = None
        try:
            broker, adapter, effective_tenant = await self._resolve_context(
                principal=principal,
                broker_id=broker_id,
                requested_tenant=tenant,
                is_write=True,
                write_kind=write_kind,
                confirm=confirm,
                entity_type=entity_type,
                entity_id=target_id,
                attributes=attributes,
            )
            if context_urls:
                self._sdm.validate_context_urls(
                    context_urls,
                    broker_allowlist=broker.allowed_context_urls,
                )

            installation = await self._repo.get_installation(principal.installation_id)
            perms = installation.permissions if installation else InstallationPermissions()
            approval_meta: dict[str, Any] | None = None
            if perms.require_write_confirmation:
                payload_sha256 = compute_write_payload_hash(
                    operation_type=action,
                    broker_id=broker_id,
                    tenant=effective_tenant,
                    target_id=target_id,
                    payload=payload_for_hash,
                    context_urls=context_urls,
                )
                if approval_id is None or not approval_id.strip():
                    now = datetime.now(UTC)
                    pending = WriteApprovalRequest(
                        approval_id=f"apr_{uuid.uuid4().hex[:20]}",
                        installation_id=principal.installation_id,
                        requester_subject=principal.subject,
                        broker_id=broker_id,
                        tenant=effective_tenant,
                        operation_type=action,
                        target_id=target_id,
                        payload_sha256=payload_sha256,
                        summary=f"{action} on {broker_id} ({target_id})",
                        status=ApprovalStatus.PENDING,
                        expires_at=now + timedelta(seconds=approval_ttl_seconds),
                        created_at=now,
                    )
                    await self._repo.create_write_approval(pending)
                    raise DomainError(
                        code=ErrorCode.APPROVAL_REQUIRED,
                        message=(
                            "Human operator approval is required in the admin panel before "
                            f"executing '{action}'. Approve '{pending.approval_id}' and retry."
                        ),
                        http_status=403,
                        details={
                            "approval_id": pending.approval_id,
                            "status": ApprovalStatus.PENDING.value,
                            "payload_sha256": payload_sha256,
                            "expires_at": pending.expires_at.isoformat(),
                        },
                    )
                consumed = await self._repo.consume_write_approval(
                    principal.installation_id,
                    approval_id=approval_id.strip(),
                    requester_subject=principal.subject,
                    broker_id=broker_id,
                    tenant=effective_tenant,
                    operation_type=action,
                    target_id=target_id,
                    payload_sha256=payload_sha256,
                )
                approval_meta = {
                    "approval_id": consumed.approval_id,
                    "approver_subject": consumed.approver_subject,
                }

            creds = await self._secrets.resolve_broker_credentials(broker)
            result = await fn(broker, adapter, creds, effective_tenant)
            self._query_cache.invalidate_broker(
                installation_id=principal.installation_id,
                broker_id=broker_id,
                tenant=effective_tenant,
            )
            await self._emit_audit(
                principal=principal,
                action=action,
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata=approval_meta,
            )
            return result
        except DomainError as exc:
            decision = "DENY" if exc.http_status in (401, 403) else "ERROR"
            if (
                exc.code == ErrorCode.APPROVAL_REQUIRED
                and exc.details
                and exc.details.get("status") == ApprovalStatus.PENDING.value
            ):
                decision = "PENDING_APPROVAL"
            await self._emit_audit(
                principal=principal,
                action=action,
                broker_id=broker_id,
                tenant=effective_tenant,
                decision=decision,
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def upsert_entity(
        self,
        *,
        principal: Principal,
        command: EntityWriteCommand,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        return await self._execute_write(
            principal=principal,
            action="upsert_entity",
            write_kind="entity_write",
            broker_id=command.broker_id,
            tenant=command.tenant,
            confirm=command.confirm,
            target_id=str(command.entity.get("id") or ""),
            payload_for_hash={"entity": command.entity},
            approval_id=command.approval_id,
            context_urls=command.context_urls,
            entity_type=str(command.entity.get("type") or "") or None,
            attributes=tuple(k for k in command.entity if k not in ("id", "type", "@context")),
            trace_id=trace_id,
            request_id=request_id,
            fn=lambda broker, adapter, creds, eff_tenant: adapter.upsert_entity(
                broker, creds, entity=command.entity, tenant=eff_tenant
            ),
        )

    async def patch_entity(
        self,
        *,
        principal: Principal,
        command: EntityPatchCommand,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        return await self._execute_write(
            principal=principal,
            action="patch_entity",
            write_kind="entity_write",
            broker_id=command.broker_id,
            tenant=command.tenant,
            confirm=command.confirm,
            target_id=command.entity_id,
            payload_for_hash={"attributes": command.attributes},
            approval_id=command.approval_id,
            context_urls=command.context_urls,
            attributes=tuple(command.attributes.keys()),
            trace_id=trace_id,
            request_id=request_id,
            fn=lambda broker, adapter, creds, eff_tenant: adapter.patch_entity(
                broker,
                creds,
                entity_id=command.entity_id,
                attributes=command.attributes,
                tenant=eff_tenant,
            ),
        )

    async def delete_entity(
        self,
        *,
        principal: Principal,
        broker_id: str,
        entity_id: str,
        tenant: str | None = None,
        confirm: bool = False,
        approval_id: str | None = None,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not entity_id.strip():
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message="entity_id is required.",
                http_status=400,
            )
        clean_id = entity_id.strip()
        return await self._execute_write(
            principal=principal,
            action="delete_entity",
            write_kind="entity_delete",
            broker_id=broker_id,
            tenant=tenant,
            confirm=confirm,
            target_id=clean_id,
            payload_for_hash={"entity_id": clean_id},
            approval_id=approval_id,
            trace_id=trace_id,
            request_id=request_id,
            fn=lambda broker, adapter, creds, eff_tenant: adapter.delete_entity(
                broker, creds, entity_id=clean_id, tenant=eff_tenant
            ),
        )

    async def create_subscription(
        self,
        *,
        principal: Principal,
        command: SubscriptionCreateCommand,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        sub_target = str(command.subscription.get("id") or "new-subscription")
        return await self._execute_write(
            principal=principal,
            action="create_subscription",
            write_kind="subscription_write",
            broker_id=command.broker_id,
            tenant=command.tenant,
            confirm=command.confirm,
            target_id=sub_target,
            payload_for_hash={"subscription": command.subscription},
            approval_id=command.approval_id,
            context_urls=command.context_urls,
            trace_id=trace_id,
            request_id=request_id,
            fn=lambda broker, adapter, creds, eff_tenant: adapter.create_subscription(
                broker, creds, subscription=command.subscription, tenant=eff_tenant
            ),
        )

    async def delete_subscription(
        self,
        *,
        principal: Principal,
        broker_id: str,
        subscription_id: str,
        tenant: str | None = None,
        confirm: bool = False,
        approval_id: str | None = None,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if not subscription_id.strip():
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message="subscription_id is required.",
                http_status=400,
            )
        clean_id = subscription_id.strip()
        return await self._execute_write(
            principal=principal,
            action="delete_subscription",
            write_kind="subscription_write",
            broker_id=broker_id,
            tenant=tenant,
            confirm=confirm,
            target_id=clean_id,
            payload_for_hash={"subscription_id": clean_id},
            approval_id=approval_id,
            trace_id=trace_id,
            request_id=request_id,
            fn=lambda broker, adapter, creds, eff_tenant: adapter.delete_subscription(
                broker, creds, subscription_id=clean_id, tenant=eff_tenant
            ),
        )

    async def list_broker_events(
        self,
        *,
        principal: Principal,
        broker_id: str | None = None,
        subscription_id: str | None = None,
        tenant: str | None = None,
        entity_id: str | None = None,
        entity_type: str | None = None,
        since: str | None = None,
        limit: int = 20,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> list[BrokerNotificationEvent]:
        started = time.monotonic()
        effective_tenant: str | None = tenant
        try:
            since_dt: datetime | None = None
            if since and since.strip():
                try:
                    parsed = datetime.fromisoformat(since.strip().replace("Z", "+00:00"))
                    since_dt = parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
                except ValueError as exc:
                    raise DomainError(
                        code=ErrorCode.VALIDATION_FAILED,
                        message="since must be a valid ISO-8601 timestamp.",
                        http_status=400,
                    ) from exc

            bounded_limit = max(1, min(limit, 100))
            fetch_limit = (
                min(100, bounded_limit * 3)
                if (entity_id or entity_type or since_dt)
                else bounded_limit
            )
            # Every broker goes through the full gate (entitlement, plan feature, group scope,
            # ABAC, tenant intersection). Without a broker_id, only brokers that pass are read.
            if broker_id is not None:
                targets = [broker_id]
            else:
                require_scope(principal, SCOPE_NGSI_READ)
                targets = [
                    b.broker_id for b in await self._repo.list_brokers(principal.installation_id)
                ]
            events: list[BrokerNotificationEvent] = []
            last_denial: DomainError | None = None
            authorized = 0
            for target in targets:
                try:
                    _, _, target_tenant = await self._resolve_context(
                        principal=principal,
                        broker_id=target,
                        requested_tenant=tenant,
                        operation_kind="webhook_push",
                    )
                except DomainError as denial:
                    if broker_id is not None:
                        raise
                    last_denial = denial
                    continue
                authorized += 1
                if broker_id is not None:
                    effective_tenant = target_tenant
                events.extend(
                    await self._repo.list_broker_events(
                        principal.installation_id,
                        broker_id=target,
                        tenant=target_tenant,
                        subscription_id=subscription_id,
                        limit=fetch_limit,
                    )
                )
            if authorized == 0 and last_denial is not None:
                raise last_denial
            events.sort(key=lambda e: e.received_at, reverse=True)
            if entity_id:
                events = [e for e in events if entity_id in e.entity_ids]
            if entity_type:
                events = [e for e in events if entity_type in e.entity_types]
            if since_dt is not None:
                events = [e for e in events if e.received_at >= since_dt]
            events = events[:bounded_limit]
            await self._emit_audit(
                principal=principal,
                action="get_recent_broker_events",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"returned_count": len(events)},
            )
            return events
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="get_recent_broker_events",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    # ------------------------------------------------------------------
    # Phase 1: FIWARE IoT Agent Discovery, Inspection & Diagnostics
    # ------------------------------------------------------------------

    async def _resolve_iot_context(
        self,
        *,
        principal: Principal,
        agent_id: str,
        requested_tenant: str | None,
        operation_kind: str = "read",
        entity_id: str | None = None,
        entity_type: str | None = None,
        attributes: tuple[str, ...] = (),
    ) -> tuple[IoTAgentProfile, IoTAgentPort, str | None]:
        (
            installation,
            _org,
            _billing_subject,
            snapshot,
            tier,
        ) = await self._resolve_org_entitlement(
            installation_id=principal.installation_id,
            issuer=principal.issuer,
            fallback_subject=principal.subject,
        )
        marketplace_enforced = installation.marketplace_enforced if installation else False
        permissions = installation.permissions if installation else InstallationPermissions()

        agent = await self._repo.get_iot_agent(principal.installation_id, agent_id)
        if agent is None:
            raise DomainError(
                code=ErrorCode.NOT_FOUND,
                message=f"IoT Agent '{agent_id}' was not found in this installation.",
                http_status=404,
            )
        if marketplace_enforced:
            spec = get_plan_spec(tier)
            if spec.max_iot_agents == 0:
                raise DomainError(
                    code=ErrorCode.FORBIDDEN,
                    message="IoT Agent discovery requires Starter tier or higher.",
                    http_status=403,
                    details={
                        "entitlement_outcome": EntitlementOutcome.DENIED_FEATURE_NOT_INCLUDED.value
                    },
                )

        effective_tenant = authorize_iot_agent_read(
            principal=principal,
            agent=agent,
            requested_tenant=requested_tenant,
            required_scope=SCOPE_NGSI_READ,
            snapshot=snapshot,
            marketplace_enforced=marketplace_enforced,
            permissions=permissions,
            operation_kind=operation_kind,
        )
        if self._iot_agent is None:
            raise DomainError(
                code=ErrorCode.CAPABILITY_UNSUPPORTED,
                message="IoT Agent adapter is not configured on this instance.",
                http_status=501,
            )
        await self._evaluate_policy(
            principal=principal,
            broker_id=agent.agent_id,
            tenant=effective_tenant,
            action=operation_kind,
            entity_type=entity_type,
            entity_id=entity_id,
            attributes=attributes,
        )
        return agent, self._iot_agent, effective_tenant

    async def _resolve_iot_credentials(self, agent: IoTAgentProfile) -> BrokerCredentials:
        if agent.auth_mode == BrokerAuthMode.NONE:
            return BrokerCredentials(headers={})
        synthetic_profile = BrokerProfile(
            broker_id=agent.agent_id,
            installation_id=agent.installation_id,
            display_name=agent.display_name,
            vendor=BrokerVendor.ORION_V2,
            base_url=agent.base_url,
            allowed_tenants=agent.allowed_tenants,
            allowed_context_urls=(),
            auth_mode=agent.auth_mode,
            secret_ref=agent.secret_ref,
        )
        return await self._secrets.resolve_broker_credentials(synthetic_profile)

    async def list_iot_agents(
        self,
        *,
        principal: Principal,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> list[IoTAgentProfile]:
        started = time.monotonic()
        try:
            require_scope(principal, SCOPE_NGSI_READ)
            await self._evaluate_policy(
                principal=principal,
                broker_id="*",
                tenant=None,
                action="discovery",
            )
            agents = await self._repo.list_iot_agents(principal.installation_id)
            await self._emit_audit(
                principal=principal,
                action="list_iot_agents",
                broker_id=None,
                tenant=None,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"count": len(agents)},
            )
            return agents
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="list_iot_agents",
                broker_id=None,
                tenant=None,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def get_iot_agent(
        self,
        *,
        principal: Principal,
        agent_id: str,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> IoTAgentProfile:
        started = time.monotonic()
        try:
            agent, _, _ = await self._resolve_iot_context(
                principal=principal,
                agent_id=agent_id,
                requested_tenant=None,
                operation_kind="discovery",
            )
            await self._emit_audit(
                principal=principal,
                action="get_iot_agent",
                broker_id=agent.broker_id,
                tenant=None,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"agent_id": agent_id},
            )
            return agent
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="get_iot_agent",
                broker_id=None,
                tenant=None,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"agent_id": agent_id},
            )
            raise

    async def probe_iot_agent(
        self,
        *,
        principal: Principal,
        agent_id: str,
        action: str = "get_iot_agent_health",
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> tuple[IoTAgentProfile, dict[str, Any]]:
        started = time.monotonic()
        agent: IoTAgentProfile | None = None
        try:
            agent, adapter, _ = await self._resolve_iot_context(
                principal=principal,
                agent_id=agent_id,
                requested_tenant=None,
                operation_kind="discovery",
            )
            creds = await self._resolve_iot_credentials(agent)
            now = datetime.now(UTC)
            try:
                caps, version, about = await adapter.probe_agent(agent, creds)
            except DomainError as exc:
                failed = replace(agent, last_probed_at=now, last_probe_ok=False)
                await self._repo.upsert_iot_agent(failed)
                raise exc
            updated = replace(
                agent,
                capabilities=caps,
                version=version or agent.version,
                last_probed_at=now,
                last_probe_ok=True,
            )
            saved = await self._repo.upsert_iot_agent(updated)
            await self._emit_audit(
                principal=principal,
                action=action,
                broker_id=saved.broker_id,
                tenant=None,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"agent_id": agent_id, "probe_ok": True},
            )
            return saved, about
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action=action,
                broker_id=agent.broker_id if agent else None,
                tenant=None,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"agent_id": agent_id},
            )
            raise

    async def list_registered_devices(
        self,
        *,
        principal: Principal,
        agent_id: str,
        tenant: str | None = None,
        limit: int = 50,
        offset: int = 0,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> list[RegisteredDevice]:
        started = time.monotonic()
        effective_tenant: str | None = None
        agent: IoTAgentProfile | None = None
        try:
            agent, adapter, effective_tenant = await self._resolve_iot_context(
                principal=principal,
                agent_id=agent_id,
                requested_tenant=tenant,
                operation_kind="read",
            )
            creds = await self._resolve_iot_credentials(agent)
            devices = await adapter.list_devices(
                agent,
                creds,
                tenant=effective_tenant,
                limit=max(1, min(limit, 100)),
                offset=max(0, offset),
            )
            await self._emit_audit(
                principal=principal,
                action="list_registered_devices",
                broker_id=agent.broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"agent_id": agent_id, "count": len(devices)},
            )
            return devices
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="list_registered_devices",
                broker_id=agent.broker_id if agent else None,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"agent_id": agent_id},
            )
            raise

    async def get_device_details(
        self,
        *,
        principal: Principal,
        agent_id: str,
        device_id: str,
        tenant: str | None = None,
        action: str = "get_device_details",
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> RegisteredDevice:
        started = time.monotonic()
        effective_tenant: str | None = None
        agent: IoTAgentProfile | None = None
        try:
            agent, adapter, effective_tenant = await self._resolve_iot_context(
                principal=principal,
                agent_id=agent_id,
                requested_tenant=tenant,
                operation_kind="read",
            )
            creds = await self._resolve_iot_credentials(agent)
            device = await adapter.get_device(
                agent, creds, device_id=device_id, tenant=effective_tenant
            )
            await self._emit_audit(
                principal=principal,
                action=action,
                broker_id=agent.broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"agent_id": agent_id, "device_id": device_id},
            )
            return device
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action=action,
                broker_id=agent.broker_id if agent else None,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"agent_id": agent_id, "device_id": device_id},
            )
            raise

    async def _fetch_linked_broker_entity(
        self,
        *,
        principal: Principal,
        agent: IoTAgentProfile,
        entity_id: str,
        tenant: str | None,
    ) -> tuple[dict[str, Any] | None, str | None]:
        """Attempt best-effort read of the device's linked twin entity in the Context Broker."""
        if not agent.broker_id or not entity_id:
            return None, "no_linked_broker"
        try:
            (
                broker,
                broker_adapter,
                broker_tenant,
                denied_attrs,
            ) = await self._resolve_context_with_policy(
                principal=principal,
                broker_id=agent.broker_id,
                requested_tenant=tenant,
                operation_kind="read",
                entity_id=entity_id,
            )
            creds = await self._secrets.resolve_broker_credentials(broker)
            entity = await broker_adapter.get_entity(
                broker,
                creds,
                entity_id=entity_id,
                tenant=broker_tenant,
                projection=ProjectionFormat.KEY_VALUES,
                pick=(),
                omit=(),
            )
            post_denied = await self._evaluate_policy(
                principal=principal,
                broker_id=broker.broker_id,
                tenant=broker_tenant,
                action="read",
                entity_type=str(entity.get("type") or "") or None,
                entity_id=entity_id,
                attributes=tuple(k for k in entity if k not in ("id", "type", "@context")),
            )
            return self._redact_entity_attributes(
                entity, tuple(dict.fromkeys([*denied_attrs, *post_denied]))
            ), None
        except DomainError as exc:
            return None, f"{exc.code.value}:{exc.message}"

    async def get_device_entity_mapping(
        self,
        *,
        principal: Principal,
        agent_id: str,
        device_id: str,
        tenant: str | None = None,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        effective_tenant: str | None = None
        agent: IoTAgentProfile | None = None
        try:
            agent, adapter, effective_tenant = await self._resolve_iot_context(
                principal=principal,
                agent_id=agent_id,
                requested_tenant=tenant,
                operation_kind="read",
            )
            creds = await self._resolve_iot_credentials(agent)
            device = await adapter.get_device(
                agent, creds, device_id=device_id, tenant=effective_tenant
            )
            stored_mappings = [
                m
                for m in await self._repo.list_device_mappings(
                    principal.installation_id,
                    agent_id=agent_id,
                )
                if m.device_id == device_id
            ]
            entity, broker_note = await self._fetch_linked_broker_entity(
                principal=principal,
                agent=agent,
                entity_id=device.entity_name,
                tenant=effective_tenant,
            )
            await self._emit_audit(
                principal=principal,
                action="get_device_entity_mapping",
                broker_id=agent.broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"agent_id": agent_id, "device_id": device_id},
            )
            return {
                "agent_id": agent_id,
                "device_id": device.device_id,
                "broker_id": agent.broker_id,
                "entity_name": device.entity_name,
                "entity_type": device.entity_type,
                "broker_entity_found": entity is not None,
                "broker_entity": entity,
                "broker_lookup_note": broker_note,
                "explicit_asset_mappings": [
                    {
                        "entity_id": m.entity_id,
                        "entity_type": m.entity_type,
                        "asset_id": m.asset_id,
                        "parent_entity_id": m.parent_entity_id,
                        "location": m.location,
                        "metadata": m.metadata,
                    }
                    for m in stored_mappings
                ],
            }
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="get_device_entity_mapping",
                broker_id=agent.broker_id if agent else None,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"agent_id": agent_id, "device_id": device_id},
            )
            raise

    async def list_device_attributes(
        self,
        *,
        principal: Principal,
        agent_id: str,
        device_id: str,
        tenant: str | None = None,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        effective_tenant: str | None = None
        agent: IoTAgentProfile | None = None
        try:
            agent, adapter, effective_tenant = await self._resolve_iot_context(
                principal=principal,
                agent_id=agent_id,
                requested_tenant=tenant,
                operation_kind="read",
            )
            creds = await self._resolve_iot_credentials(agent)
            device = await adapter.get_device(
                agent, creds, device_id=device_id, tenant=effective_tenant
            )
            entity, _ = await self._fetch_linked_broker_entity(
                principal=principal,
                agent=agent,
                entity_id=device.entity_name,
                tenant=effective_tenant,
            )
            broker_attr_names = sorted(
                k for k in (entity or {}).keys() if k not in ("id", "type", "@context")
            )
            await self._emit_audit(
                principal=principal,
                action="list_device_attributes",
                broker_id=agent.broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"agent_id": agent_id, "device_id": device_id},
            )
            return {
                "agent_id": agent_id,
                "device_id": device.device_id,
                "entity_name": device.entity_name,
                "active_attributes": list(device.attributes),
                "lazy_attributes": list(device.lazy),
                "commands": list(device.commands),
                "static_attributes": list(device.static_attributes),
                "broker_observed_attribute_names": broker_attr_names,
            }
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="list_device_attributes",
                broker_id=agent.broker_id if agent else None,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"agent_id": agent_id, "device_id": device_id},
            )
            raise

    async def diagnose_device(
        self,
        *,
        principal: Principal,
        agent_id: str,
        device_id: str,
        tenant: str | None = None,
        stale_threshold_seconds: int = 3600,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Inspect IoT Agent registration, service groups, and broker twin freshness.

        Strictly separates directly ``observed`` facts from heuristic ``inferred`` hints.
        """
        started = time.monotonic()
        effective_tenant: str | None = None
        agent: IoTAgentProfile | None = None
        try:
            agent, adapter, effective_tenant = await self._resolve_iot_context(
                principal=principal,
                agent_id=agent_id,
                requested_tenant=tenant,
                operation_kind="read",
            )
            creds = await self._resolve_iot_credentials(agent)
            device = await adapter.get_device(
                agent, creds, device_id=device_id, tenant=effective_tenant
            )
            services = await adapter.list_services(agent, creds, tenant=effective_tenant, limit=50)
            matching_services = [
                {
                    "entity_type": s.get("entity_type"),
                    "resource": s.get("resource"),
                    "cbroker": s.get("cbroker"),
                }
                for s in services
                if isinstance(s, dict) and s.get("entity_type") == device.entity_type
            ]
            entity, broker_note = await self._fetch_linked_broker_entity(
                principal=principal,
                agent=agent,
                entity_id=device.entity_name,
                tenant=effective_tenant,
            )

            registered_attr_names = [
                str(a["name"]) for a in device.attributes if isinstance(a, dict) and a.get("name")
            ]
            broker_attr_names = (
                sorted(k for k in entity.keys() if k not in ("id", "type", "@context"))
                if entity is not None
                else []
            )
            missing_in_broker = [
                name for name in registered_attr_names if name not in broker_attr_names
            ]

            observed_ts_raw: str | None = None
            age_seconds: int | None = None
            if entity is not None:
                for ts_key in ("TimeInstant", "dateObserved", "observedAt", "modifiedAt"):
                    candidate = entity.get(ts_key)
                    if isinstance(candidate, dict):
                        candidate = candidate.get("value")
                    if isinstance(candidate, str) and candidate.strip():
                        observed_ts_raw = candidate.strip()
                        try:
                            parsed_dt = datetime.fromisoformat(
                                observed_ts_raw.replace("Z", "+00:00")
                            )
                            if parsed_dt.tzinfo is None:
                                parsed_dt = parsed_dt.replace(tzinfo=UTC)
                            age_seconds = max(
                                0, int((datetime.now(UTC) - parsed_dt).total_seconds())
                            )
                        except ValueError:
                            age_seconds = None
                        break

            inferred_hints: list[dict[str, str]] = []
            if not agent.broker_id:
                inferred_hints.append(
                    {
                        "code": "no_linked_broker",
                        "evidence_tier": "inferred",
                        "summary": (
                            "IoT Agent profile has no linked broker_id; "
                            "broker-side verification skipped."
                        ),
                    }
                )
            elif entity is None:
                is_entity_missing = broker_note is not None and (
                    broker_note.startswith("ENTITY_NOT_FOUND:")
                    or broker_note.startswith("NOT_FOUND:")
                )
                inferred_hints.append(
                    {
                        "code": (
                            "entity_not_materialized"
                            if is_entity_missing
                            else "linked_broker_unreachable"
                        ),
                        "evidence_tier": "inferred",
                        "summary": (
                            "Device is registered in IoT Agent but its target entity was not found "
                            "in the linked Context Broker (check telemetry or IOTA_CB_HOST)."
                            if is_entity_missing
                            else f"Linked broker could not be queried ({broker_note})."
                        ),
                    }
                )
            else:
                if missing_in_broker:
                    inferred_hints.append(
                        {
                            "code": "missing_registered_attributes",
                            "evidence_tier": "inferred",
                            "summary": (
                                f"Registered attributes {missing_in_broker} are not yet "
                                "present on the broker entity."
                            ),
                        }
                    )
                if age_seconds is not None and age_seconds > stale_threshold_seconds:
                    inferred_hints.append(
                        {
                            "code": "stale_telemetry",
                            "evidence_tier": "inferred",
                            "summary": (
                                f"Latest observed timestamp is {age_seconds}s old "
                                f"(threshold={stale_threshold_seconds}s)."
                            ),
                        }
                    )
                if not inferred_hints:
                    inferred_hints.append(
                        {
                            "code": "healthy_ingestion_path",
                            "evidence_tier": "inferred",
                            "summary": (
                                "Device registration, matching entity in Context Broker, "
                                "and registered attributes are present."
                            ),
                        }
                    )

            await self._emit_audit(
                principal=principal,
                action="diagnose_device",
                broker_id=agent.broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"agent_id": agent_id, "device_id": device_id},
            )
            return {
                "agent_id": agent_id,
                "device_id": device.device_id,
                "observed": {
                    "evidence_tier": "observed",
                    "registration_present": True,
                    "protocol": device.protocol,
                    "transport": device.transport,
                    "entity_name": device.entity_name,
                    "entity_type": device.entity_type,
                    "matching_service_groups": matching_services,
                    "linked_broker_id": agent.broker_id,
                    "broker_entity_found": entity is not None,
                    "broker_lookup_note": broker_note,
                    "registered_attributes": registered_attr_names,
                    "present_in_broker": broker_attr_names,
                    "missing_in_broker": missing_in_broker,
                    "latest_timestamp": observed_ts_raw,
                    "timestamp_age_seconds": age_seconds,
                },
                "inferred": inferred_hints,
            }
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="diagnose_device",
                broker_id=agent.broker_id if agent else None,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"agent_id": agent_id, "device_id": device_id},
            )
            raise

    async def list_device_mappings(
        self,
        *,
        principal: Principal,
        agent_id: str | None = None,
        asset_id: str | None = None,
        entity_id: str | None = None,
        limit: int = 100,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> list[DeviceEntityMapping]:
        started = time.monotonic()
        try:
            require_scope(principal, SCOPE_NGSI_READ)
            await self._evaluate_policy(
                principal=principal,
                broker_id="*",
                tenant=None,
                action="read",
                entity_id=entity_id,
            )
            perms = await self.get_permissions(principal.installation_id)
            if not perms.allow_reads:
                raise DomainError(
                    code=ErrorCode.FORBIDDEN,
                    message="Device mapping reads are disabled in panel permissions.",
                    http_status=403,
                )
            mappings = await self._repo.list_device_mappings(
                principal.installation_id,
                agent_id=agent_id,
                asset_id=asset_id,
                entity_id=entity_id,
                limit=limit,
            )
            await self._emit_audit(
                principal=principal,
                action="list_device_mappings",
                broker_id=None,
                tenant=None,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"count": len(mappings)},
            )
            return mappings
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="list_device_mappings",
                broker_id=None,
                tenant=None,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def upsert_device_mapping(
        self,
        *,
        principal: Principal,
        mapping: DeviceEntityMapping,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> DeviceEntityMapping:
        started = time.monotonic()
        require_any_role(principal, ADMIN_ROLES, action_label="upsert device twin mappings")
        if mapping.installation_id != principal.installation_id:
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message="Mapping installation_id mismatch.",
                http_status=403,
            )
        saved = await self._repo.upsert_device_mapping(mapping)
        await self._emit_audit(
            principal=principal,
            action="upsert_device_mapping",
            broker_id=saved.broker_id,
            tenant=None,
            decision="ALLOW",
            error_code=None,
            started=started,
            trace_id=trace_id,
            request_id=request_id,
            metadata={"agent_id": saved.agent_id, "device_id": saved.device_id},
        )
        return saved

    # ------------------------------------------------------------------
    # Phase 2: Query Planner, Cross-Broker Federation & Query Cache
    # ------------------------------------------------------------------

    def invalidate_broker_cache(
        self,
        installation_id: str,
        broker_id: str,
        tenant: str | None = None,
    ) -> int:
        """Invalidate installation/broker read cache on writes or incoming webhooks."""
        return self._query_cache.invalidate_broker(
            installation_id=installation_id,
            broker_id=broker_id,
            tenant=tenant,
        )

    async def get_query_cache_stats(
        self,
        *,
        principal: Principal,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        try:
            require_scope(principal, SCOPE_NGSI_READ)
            await self._evaluate_policy(
                principal=principal,
                broker_id="*",
                tenant=None,
                action="discovery",
            )
            stats = self._query_cache.stats(installation_id=principal.installation_id)
            await self._emit_audit(
                principal=principal,
                action="get_query_cache_stats",
                broker_id=None,
                tenant=None,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            return {"installation_id": principal.installation_id, **stats}
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="get_query_cache_stats",
                broker_id=None,
                tenant=None,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def plan_unified_query(
        self,
        *,
        principal: Principal,
        operation: str = "entity",
        broker_ids: tuple[str, ...] = (),
        entity_type: str | None = None,
        entity_id: str | None = None,
        id_pattern: str | None = None,
        q: str | None = None,
        georel: str | None = None,
        geometry: str | None = None,
        coordinates: str | None = None,
        scope_q: str | None = None,
        pick: tuple[str, ...] = (),
        omit: tuple[str, ...] = (),
        projection: ProjectionFormat = ProjectionFormat.KEY_VALUES,
        tenant: str | None = None,
        timerel: TemporalRelation = TemporalRelation.AFTER,
        time_at: str | None = None,
        end_time_at: str | None = None,
        aggr_methods: tuple[AggregationMethod, ...] = (),
        aggr_period_duration: str | None = None,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        try:
            require_scope(principal, SCOPE_NGSI_READ)
            await self._evaluate_policy(
                principal=principal,
                broker_id=",".join(broker_ids) if broker_ids else "*",
                tenant=tenant,
                action="discovery",
                entity_type=entity_type,
                entity_id=entity_id,
            )
            all_brokers = await self._repo.list_brokers(principal.installation_id)
            selected = (
                tuple(b for b in all_brokers if b.broker_id in broker_ids)
                if broker_ids
                else tuple(all_brokers)
            )
            iot_agents = tuple(await self._repo.list_iot_agents(principal.installation_id))

            if operation == "temporal":
                if not time_at:
                    raise DomainError(
                        code=ErrorCode.VALIDATION_FAILED,
                        message="time_at is required for temporal query plans.",
                        http_status=400,
                    )
                t_query = TemporalEntityQuery(
                    broker_id=selected[0].broker_id if selected else "plan",
                    entity_type=entity_type,
                    entity_id=entity_id,
                    id_pattern=id_pattern,
                    timerel=timerel,
                    time_at=time_at,
                    end_time_at=end_time_at,
                    aggr_methods=aggr_methods,
                    aggr_period_duration=aggr_period_duration,
                    tenant=tenant,
                )
                plan = plan_temporal_query(t_query, brokers=selected)
            else:
                e_query = EntityQuery(
                    broker_id=selected[0].broker_id if selected else "plan",
                    entity_type=entity_type,
                    id_pattern=id_pattern,
                    q=q,
                    georel=georel,
                    geometry=geometry,
                    coordinates=coordinates,
                    scope_q=scope_q,
                    pick=pick,
                    omit=omit,
                    projection=projection,
                    tenant=tenant,
                )
                plan = plan_from_entity_query(e_query, brokers=selected, iot_agents=iot_agents)

            result = {
                "operation": plan.operation,
                "steps": [
                    {
                        "target_id": s.target_id,
                        "target_kind": s.target_kind.value,
                        "tenant": s.tenant,
                        "effective_projection": s.effective_projection,
                        "capabilities_used": list(s.capabilities_used),
                        "notes": list(s.notes),
                    }
                    for s in plan.steps
                ],
                "skipped_targets": plan.skipped_targets,
                "warnings": list(plan.warnings),
                "fallback_applied": plan.fallback_applied,
            }
            await self._emit_audit(
                principal=principal,
                action="plan_query",
                broker_id=None,
                tenant=tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"step_count": len(plan.steps)},
            )
            return result
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="plan_query",
                broker_id=None,
                tenant=tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    # ------------------------------------------------------------------
    # Phase 3: Relationship Graph, Asset Hierarchy, SDM & Provenance
    # ------------------------------------------------------------------

    async def traverse_relationship_graph(
        self,
        *,
        principal: Principal,
        broker_id: str,
        root_entity_id: str,
        tenant: str | None = None,
        max_depth: int = 2,
        max_nodes: int = 25,
        relationship_filter: tuple[str, ...] = (),
        include_reverse: bool = False,
        reverse_relationships: tuple[str, ...] = (),
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Bounded breadth-first Digital Twin graph traversal with cycle & auth guards."""
        started = time.monotonic()
        effective_tenant: str | None = None
        try:
            bounded_depth = max(1, min(max_depth, 4))
            bounded_nodes = max(1, min(max_nodes, 50))
            clean_root = root_entity_id.strip()
            if not clean_root:
                raise DomainError(
                    code=ErrorCode.VALIDATION_FAILED,
                    message="root_entity_id is required.",
                    http_status=400,
                )

            (
                broker,
                adapter,
                effective_tenant,
                root_denied,
            ) = await self._resolve_context_with_policy(
                principal=principal,
                broker_id=broker_id,
                requested_tenant=tenant,
                operation_kind="read",
                entity_id=clean_root,
            )
            creds = await self._secrets.resolve_broker_credentials(broker)
            projection = (
                ProjectionFormat.KEY_VALUES.value
                if broker.vendor == BrokerVendor.ORION_V2
                else ProjectionFormat.NORMALIZED.value
            )

            visited: set[str] = set()
            nodes: list[dict[str, Any]] = []
            edges: list[dict[str, Any]] = []
            unresolved: list[dict[str, str]] = []
            queue: list[tuple[str, int]] = [(clean_root, 0)]
            retrieved_at = datetime.now(UTC).isoformat()

            while queue and len(nodes) < bounded_nodes:
                cur_id, depth = queue.pop(0)
                if cur_id in visited:
                    continue
                visited.add(cur_id)
                try:
                    entity = await adapter.get_entity(
                        broker,
                        creds,
                        entity_id=cur_id,
                        tenant=effective_tenant,
                        pick=(),
                        omit=(),
                        projection=projection,
                    )
                except DomainError as exc:
                    unresolved.append(
                        {"entity_id": cur_id, "code": exc.code.value, "message": exc.message}
                    )
                    continue

                mappings = await self._repo.list_device_mappings(
                    principal.installation_id,
                    entity_id=cur_id,
                    limit=20,
                )
                prov = extract_entity_provenance(
                    entity,
                    broker_id=broker.broker_id,
                    vendor=broker.vendor.value,
                    tenant=effective_tenant,
                    retrieved_at=retrieved_at,
                    linked_device_ids=tuple(m.device_id for m in mappings),
                )
                e_type = str(entity.get("type") or "") or None
                try:
                    node_denied = await self._evaluate_policy(
                        principal=principal,
                        broker_id=broker.broker_id,
                        tenant=effective_tenant,
                        action="read",
                        entity_type=e_type,
                        entity_id=cur_id,
                        attributes=tuple(k for k in entity if k not in ("id", "type", "@context")),
                    )
                except DomainError as exc:
                    if cur_id == clean_root:
                        raise
                    unresolved.append(
                        {"entity_id": cur_id, "code": exc.code.value, "message": exc.message}
                    )
                    continue
                redacted_entity = self._redact_entity_attributes(
                    entity, tuple(dict.fromkeys([*root_denied, *node_denied]))
                )
                tier, rank = classify_hierarchy_tier(e_type)
                nodes.append(
                    {
                        "id": cur_id,
                        "type": e_type,
                        "depth": depth,
                        "hierarchy_tier": tier,
                        "hierarchy_rank": rank,
                        "provenance": {
                            "broker_id": prov.broker_id,
                            "vendor": prov.vendor,
                            "tenant": prov.tenant,
                            "observed_at": prov.observed_at,
                            "modified_at": prov.modified_at,
                            "retrieved_at": prov.retrieved_at,
                            "linked_device_ids": list(prov.linked_device_ids),
                        },
                        "entity": redacted_entity,
                    }
                )

                for edge in extract_entity_relationships(entity):
                    if relationship_filter and edge.relationship_name not in relationship_filter:
                        continue
                    cycle = edge.target_id in visited
                    edges.append(
                        {
                            "source_id": edge.source_id,
                            "relationship": edge.relationship_name,
                            "target_id": edge.target_id,
                            "dataset_id": edge.dataset_id,
                            "source_tier": edge.source_tier,
                            "observed_at": edge.observed_at,
                            "cycle_detected": cycle,
                        }
                    )
                    if (
                        not cycle
                        and depth < bounded_depth
                        and len(nodes) + len(queue) < bounded_nodes
                    ):
                        queue.append((edge.target_id, depth + 1))

                if include_reverse and depth < bounded_depth:
                    rel_names = reverse_relationships or (
                        "isPartOf",
                        "locatedIn",
                        "controlledAsset",
                    )
                    for rel_name in rel_names:
                        if len(nodes) + len(queue) >= bounded_nodes:
                            break
                        try:
                            rev_page = await adapter.query_entities(
                                broker,
                                creds,
                                query=EntityQuery(
                                    broker_id=broker.broker_id,
                                    tenant=effective_tenant,
                                    q=f'{rel_name}=="{cur_id}"',
                                    projection=(
                                        ProjectionFormat.KEY_VALUES
                                        if broker.vendor == BrokerVendor.ORION_V2
                                        else ProjectionFormat.NORMALIZED
                                    ),
                                    limit=10,
                                ),
                                effective_tenant=effective_tenant,
                            )
                            for child in rev_page.entities:
                                child_id = str(child.get("id") or "")
                                if not child_id:
                                    continue
                                cycle = child_id in visited
                                edges.append(
                                    {
                                        "source_id": child_id,
                                        "relationship": rel_name,
                                        "target_id": cur_id,
                                        "dataset_id": None,
                                        "source_tier": "reverse_q_lookup",
                                        "observed_at": None,
                                        "cycle_detected": cycle,
                                    }
                                )
                                if not cycle and len(nodes) + len(queue) < bounded_nodes:
                                    queue.append((child_id, depth + 1))
                        except DomainError:
                            continue

            truncated = len(queue) > 0
            await self._emit_audit(
                principal=principal,
                action="traverse_relationship_graph",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"node_count": len(nodes), "edge_count": len(edges)},
            )
            return {
                "broker_id": broker_id,
                "root_entity_id": clean_root,
                "max_depth": bounded_depth,
                "max_nodes": bounded_nodes,
                "truncated": truncated,
                "node_count": len(nodes),
                "edge_count": len(edges),
                "nodes": nodes,
                "edges": edges,
                "unresolved_targets": unresolved,
            }
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="traverse_relationship_graph",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def get_asset_hierarchy(
        self,
        *,
        principal: Principal,
        broker_id: str,
        root_entity_id: str,
        tenant: str | None = None,
        max_depth: int = 3,
        max_nodes: int = 40,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Combine Digital Twin graph traversal with explicit multi-device asset mappings."""
        started = time.monotonic()
        graph = await self.traverse_relationship_graph(
            principal=principal,
            broker_id=broker_id,
            root_entity_id=root_entity_id,
            tenant=tenant,
            max_depth=max_depth,
            max_nodes=max_nodes,
            include_reverse=True,
            trace_id=trace_id,
            request_id=request_id,
        )
        by_asset_mappings = await self._repo.list_device_mappings(
            principal.installation_id,
            asset_id=root_entity_id,
            limit=100,
        )
        parent_mappings = [
            m
            for m in await self._repo.list_device_mappings(principal.installation_id, limit=200)
            if m.parent_entity_id == root_entity_id or m.entity_id == root_entity_id
        ]
        seen_keys: set[tuple[str, str, str]] = set()
        combined_devices: list[dict[str, Any]] = []
        for m in [*by_asset_mappings, *parent_mappings]:
            k = (m.agent_id, m.device_id, m.entity_id)
            if k in seen_keys:
                continue
            seen_keys.add(k)
            combined_devices.append(
                {
                    "agent_id": m.agent_id,
                    "device_id": m.device_id,
                    "entity_id": m.entity_id,
                    "entity_type": m.entity_type,
                    "asset_id": m.asset_id,
                    "parent_entity_id": m.parent_entity_id,
                    "location": m.location,
                }
            )
        tiers_present = sorted(
            {n["hierarchy_tier"] for n in graph["nodes"]},
            key=lambda t: next(
                (n["hierarchy_rank"] for n in graph["nodes"] if n["hierarchy_tier"] == t), 99
            ),
        )
        await self._emit_audit(
            principal=principal,
            action="get_asset_hierarchy",
            broker_id=broker_id,
            tenant=tenant,
            decision="ALLOW",
            error_code=None,
            started=started,
            trace_id=trace_id,
            request_id=request_id,
            metadata={"node_count": graph["node_count"], "mapped_devices": len(combined_devices)},
        )
        return {
            **graph,
            "tiers_present": tiers_present,
            "mapped_devices": combined_devices,
        }

    async def validate_sdm_entity(
        self,
        *,
        principal: Principal,
        entity: dict[str, Any],
        model_name: str | None = None,
        broker_allowlist: tuple[str, ...] = (),
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        try:
            require_scope(principal, SCOPE_SDM_READ)
            await self._evaluate_policy(
                principal=principal,
                broker_id="*",
                tenant=None,
                action="discovery",
                entity_type=model_name or str(entity.get("type") or "") or None,
                entity_id=str(entity.get("id") or "") or None,
            )
            raw_ctx = entity.get("@context")
            validated_contexts: list[str] = []
            if isinstance(raw_ctx, str):
                validated_contexts = self._sdm.validate_context_urls(
                    (raw_ctx,), broker_allowlist=broker_allowlist
                )
            elif isinstance(raw_ctx, list):
                ctx_urls = tuple(str(x) for x in raw_ctx if isinstance(x, str))
                if ctx_urls:
                    validated_contexts = self._sdm.validate_context_urls(
                        ctx_urls, broker_allowlist=broker_allowlist
                    )
            report = self._sdm.validate_entity_against_model(entity, model_name=model_name)
            report["validated_context_urls"] = validated_contexts
            await self._emit_audit(
                principal=principal,
                action="validate_sdm_entity",
                broker_id=None,
                tenant=None,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"model": report.get("model"), "valid": report.get("valid")},
            )
            return report
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="validate_sdm_entity",
                broker_id=None,
                tenant=None,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def assist_semantic_query(
        self,
        *,
        principal: Principal,
        clauses: list[dict[str, Any]],
        model_name: str | None = None,
        vendor: BrokerVendor = BrokerVendor.ORION_LD,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        try:
            require_scope(principal, SCOPE_NGSI_READ)
            await self._evaluate_policy(
                principal=principal,
                broker_id="*",
                tenant=None,
                action="discovery",
                entity_type=model_name,
            )
            parsed_clauses: list[SemanticFilterClause] = []
            for raw in clauses:
                attr = str(raw.get("attribute") or "").strip()
                op_str = str(raw.get("operator") or "eq").strip().lower()
                if "value" not in raw:
                    raise DomainError(
                        code=ErrorCode.VALIDATION_FAILED,
                        message="Each filter clause requires attribute, operator, and value.",
                        http_status=400,
                    )
                try:
                    op = FilterOperator(op_str)
                except ValueError as exc:
                    raise DomainError(
                        code=ErrorCode.VALIDATION_FAILED,
                        message=f"Unsupported filter operator '{op_str}'.",
                        http_status=400,
                    ) from exc
                parsed_clauses.append(
                    SemanticFilterClause(attribute=attr, operator=op, value=raw["value"])
                )

            schema_props: tuple[str, ...] = ()
            if model_name:
                model = self._sdm.get_bundled_model(model_name)
                if model and isinstance(model.get("properties"), list):
                    schema_props = tuple(str(p) for p in model["properties"])

            res = build_semantic_query_assistance(
                clauses=tuple(parsed_clauses),
                vendor=vendor,
                schema_properties=schema_props,
            )
            await self._emit_audit(
                principal=principal,
                action="assist_semantic_query",
                broker_id=None,
                tenant=None,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            return {
                "vendor": res.vendor.value,
                "q": res.q_expression,
                "explanation": res.explanation,
                "known_attributes": list(res.known_attributes),
                "unknown_attributes": list(res.unknown_attributes),
                "warnings": list(res.warnings),
            }
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="assist_semantic_query",
                broker_id=None,
                tenant=None,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def normalize_entity_provenance(
        self,
        *,
        principal: Principal,
        broker_id: str,
        entity_id: str,
        tenant: str | None = None,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        started = time.monotonic()
        effective_tenant: str | None = None
        try:
            broker, adapter, effective_tenant = await self._resolve_context(
                principal=principal,
                broker_id=broker_id,
                requested_tenant=tenant,
                operation_kind="read",
                entity_id=entity_id.strip(),
            )
            creds = await self._secrets.resolve_broker_credentials(broker)
            projection = (
                ProjectionFormat.KEY_VALUES.value
                if broker.vendor == BrokerVendor.ORION_V2
                else ProjectionFormat.NORMALIZED.value
            )
            entity = await adapter.get_entity(
                broker,
                creds,
                entity_id=entity_id.strip(),
                tenant=effective_tenant,
                pick=(),
                omit=(),
                projection=projection,
            )
            mappings = await self._repo.list_device_mappings(
                principal.installation_id, entity_id=entity_id.strip(), limit=25
            )
            prov = extract_entity_provenance(
                entity,
                broker_id=broker.broker_id,
                vendor=broker.vendor.value,
                tenant=effective_tenant,
                retrieved_at=datetime.now(UTC).isoformat(),
                linked_device_ids=tuple(m.device_id for m in mappings),
            )
            await self._emit_audit(
                principal=principal,
                action="normalize_entity_provenance",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            return {
                "entity_id": entity_id.strip(),
                "entity_type": entity.get("type"),
                "provenance": {
                    "broker_id": prov.broker_id,
                    "vendor": prov.vendor,
                    "tenant": prov.tenant,
                    "retrieved_at": prov.retrieved_at,
                    "observed_at": prov.observed_at,
                    "modified_at": prov.modified_at,
                    "created_at": prov.created_at,
                    "linked_device_ids": list(prov.linked_device_ids),
                },
            }
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="normalize_entity_provenance",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    # ------------------------------------------------------------------
    # Phase 4: Enterprise Governance, ODRL, Change Management & Actuation
    # ------------------------------------------------------------------

    async def preview_change_plan(
        self,
        *,
        principal: Principal,
        broker_id: str,
        operation_type: str,
        target_id: str,
        proposed_payload: dict[str, Any],
        tenant: str | None = None,
        context_urls: tuple[str, ...] = (),
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Dry-run inspection: computes payload SHA-256, attribute diff, and rollback plan."""
        started = time.monotonic()
        effective_tenant: str | None = None
        try:
            clean_target = target_id.strip()
            if not clean_target:
                raise DomainError(
                    code=ErrorCode.VALIDATION_FAILED,
                    message="target_id is required.",
                    http_status=400,
                )
            broker, adapter, effective_tenant = await self._resolve_context(
                principal=principal,
                broker_id=broker_id,
                requested_tenant=tenant,
                operation_kind="read",
                entity_type=str(proposed_payload.get("type") or "") or None,
                entity_id=clean_target,
                attributes=tuple(
                    k for k in proposed_payload if k not in ("id", "type", "@context")
                ),
            )
            creds = await self._secrets.resolve_broker_credentials(broker)
            existing_entity: dict[str, Any] | None = None
            try:
                existing_entity = await adapter.get_entity(
                    broker,
                    creds,
                    entity_id=clean_target,
                    tenant=effective_tenant,
                    pick=(),
                    omit=(),
                    projection=ProjectionFormat.KEY_VALUES.value,
                )
            except DomainError as exc:
                if exc.code not in (ErrorCode.ENTITY_NOT_FOUND, ErrorCode.NOT_FOUND):
                    raise

            added: list[str] = []
            modified: list[str] = []
            rollback_patch: dict[str, Any] = {}
            for k, new_val in proposed_payload.items():
                if k in ("id", "type", "@context"):
                    continue
                if existing_entity is None or k not in existing_entity:
                    added.append(k)
                else:
                    if existing_entity[k] != new_val:
                        modified.append(k)
                    rollback_patch[k] = existing_entity[k]

            payload_for_hash = (
                {"entity": proposed_payload}
                if operation_type == "upsert_entity"
                else {"attributes": proposed_payload}
                if operation_type == "patch_entity"
                else proposed_payload
            )
            payload_sha256 = compute_write_payload_hash(
                operation_type=operation_type,
                broker_id=broker_id,
                tenant=effective_tenant,
                target_id=clean_target,
                payload=payload_for_hash,
                context_urls=context_urls,
            )
            installation = await self._repo.get_installation(principal.installation_id)
            perms = installation.permissions if installation else InstallationPermissions()
            await self._emit_audit(
                principal=principal,
                action="preview_change_plan",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"operation_type": operation_type, "target_id": clean_target},
            )
            return {
                "dry_run": True,
                "broker_id": broker_id,
                "tenant": effective_tenant,
                "operation_type": operation_type,
                "target_id": clean_target,
                "entity_exists": existing_entity is not None,
                "approval_required": perms.require_write_confirmation,
                "payload_sha256": payload_sha256,
                "added_attributes": sorted(added),
                "modified_attributes": sorted(modified),
                "compensation": {
                    "strategy": (
                        "restore_previous_attributes"
                        if existing_entity is not None
                        else "delete_created_entity"
                    ),
                    "rollback_patch": rollback_patch,
                },
            }
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="preview_change_plan",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    async def verify_change_outcome(
        self,
        *,
        principal: Principal,
        broker_id: str,
        entity_id: str,
        expected_attributes: dict[str, Any],
        tenant: str | None = None,
        trace_id: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """Post-write verification against live Context Broker entity state."""
        started = time.monotonic()
        effective_tenant: str | None = None
        try:
            broker, adapter, effective_tenant = await self._resolve_context(
                principal=principal,
                broker_id=broker_id,
                requested_tenant=tenant,
                operation_kind="read",
                entity_id=entity_id.strip(),
                attributes=tuple(expected_attributes.keys()),
            )
            creds = await self._secrets.resolve_broker_credentials(broker)
            live = await adapter.get_entity(
                broker,
                creds,
                entity_id=entity_id.strip(),
                tenant=effective_tenant,
                pick=(),
                omit=(),
                projection=ProjectionFormat.KEY_VALUES.value,
            )
            mismatches: dict[str, dict[str, Any]] = {}
            for k, expected_val in expected_attributes.items():
                actual_val = live.get(k)
                if actual_val != expected_val:
                    mismatches[k] = {"expected": expected_val, "actual": actual_val}

            await self._emit_audit(
                principal=principal,
                action="verify_change_outcome",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="ALLOW",
                error_code=None,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
                metadata={"verified": len(mismatches) == 0},
            )
            return {
                "broker_id": broker_id,
                "entity_id": entity_id.strip(),
                "verified": len(mismatches) == 0,
                "mismatches": mismatches,
            }
        except DomainError as exc:
            await self._emit_audit(
                principal=principal,
                action="verify_change_outcome",
                broker_id=broker_id,
                tenant=effective_tenant,
                decision="DENY" if exc.http_status in (401, 403) else "ERROR",
                error_code=exc.code.value,
                started=started,
                trace_id=trace_id,
                request_id=request_id,
            )
            raise

    # ------------------------------------------------------------------
    # Multi-Organization, Team RBAC, Workspaces, ABAC & Billing
    # ------------------------------------------------------------------

    async def resolve_mcp_principal(
        self,
        principal: Principal,
        *,
        requested_workspace: str | None = None,
        has_explicit_jwt_workspace: bool = False,
    ) -> Principal:
        from contextbridge.adapters.inbound.mcp.auth import resolve_mcp_workspace_target

        return await resolve_mcp_workspace_target(
            principal=principal,
            repository=self._repo,
            requested_workspace=requested_workspace,
            has_explicit_jwt_workspace=has_explicit_jwt_workspace,
        )

    async def list_user_organizations(self, *, principal: Principal) -> list[dict[str, Any]]:
        pairs = await self._repo.list_organizations_for_user(
            issuer=principal.issuer, external_subject=principal.subject
        )
        out: list[dict[str, Any]] = []
        for org, member in pairs:
            workspaces = await self._repo.list_workspaces(org.org_id)
            out.append(
                {
                    "org_id": org.org_id,
                    "slug": org.slug,
                    "display_name": org.display_name,
                    "role": member.role.value,
                    "require_distinct_approver": org.require_distinct_approver,
                    "workspaces": [
                        {
                            "installation_id": w.installation_id,
                            "slug": w.slug,
                            "display_name": w.display_name,
                            "environment": w.environment,
                        }
                        for w in workspaces
                    ],
                }
            )
        return out

    async def create_organization(
        self,
        *,
        principal: Principal,
        slug: str,
        display_name: str,
        marketplace_enforced: bool = False,
    ) -> tuple[Organization, Installation]:
        clean_slug = slug.strip().lower()
        clean_name = display_name.strip()
        if not clean_slug or not clean_name:
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message="Organization slug and display_name are required.",
                http_status=400,
            )
        async with self._repo.quota_lock(f"orgs:{principal.subject}"):
            if marketplace_enforced:
                snap = await self._repo.get_subscription_snapshot(
                    issuer=principal.issuer, external_subject=principal.subject
                )
                tier = self._resolve_tier(snap, marketplace_enforced=True)
                owned_count = await self._repo.count_organizations_for_billing_subject(
                    principal.subject
                )
                self._enforce_quota(tier, "orgs", owned_count)
            else:
                tier = self._resolve_tier(None, marketplace_enforced=False)
                owned_count = await self._repo.count_organizations_for_billing_subject(
                    principal.subject
                )
                self._enforce_quota(tier, "orgs", owned_count)

            spec = get_plan_spec(tier)
            org_id = f"org-{clean_slug}-{uuid.uuid4().hex[:6]}"
            org = await self._repo.upsert_organization(
                Organization(
                    org_id=org_id,
                    slug=clean_slug,
                    display_name=clean_name,
                    owner_subject=principal.subject,
                    billing_subject_id=principal.subject,
                    require_distinct_approver=spec.require_distinct_approver_default,
                    audit_retention_days=spec.audit_retention_days,
                    created_at=datetime.now(UTC),
                )
            )
            await self._repo.upsert_organization_member(
                OrganizationMember(
                    org_id=org_id,
                    issuer=principal.issuer,
                    external_subject=principal.subject,
                    role=OrgRole.OWNER,
                    status="active",
                    joined_at=datetime.now(UTC),
                )
            )
            ws = await self._repo.create_workspace(
                org_id=org_id,
                installation_id=f"ws-{clean_slug}-prod-{uuid.uuid4().hex[:6]}",
                slug="production",
                display_name=f"{clean_name} Production",
                environment="production",
                marketplace_enforced=marketplace_enforced,
                owner_subject=principal.subject,
            )
            return org, ws

    async def list_workspaces(self, *, principal: Principal, org_id: str) -> list[Installation]:
        await self._require_org_membership(principal=principal, org_id=org_id)
        return await self._repo.list_workspaces(org_id)

    async def create_workspace(
        self,
        *,
        principal: Principal,
        org_id: str,
        slug: str,
        display_name: str,
        environment: str = "production",
    ) -> Installation:
        org, _ = await self._require_org_membership(
            principal=principal,
            org_id=org_id,
            allowed_roles=frozenset({OrgRole.OWNER, OrgRole.ADMIN}),
        )
        async with self._repo.quota_lock(f"workspaces:{org_id}"):
            existing = await self._repo.list_workspaces(org_id)
            ws_enforced = any(w.marketplace_enforced for w in existing)
            billing_sub = org.billing_subject_id or org.owner_subject
            snap = (
                await self._repo.get_subscription_snapshot(
                    issuer=principal.issuer, external_subject=billing_sub
                )
                if ws_enforced
                else None
            )
            tier = self._resolve_tier(snap, marketplace_enforced=ws_enforced)
            self._enforce_quota(tier, "workspaces", len(existing))
            clean_slug = slug.strip().lower()
            ws_id = f"ws-{org_id[:16]}-{clean_slug}-{uuid.uuid4().hex[:6]}"
            return await self._repo.create_workspace(
                org_id=org_id,
                installation_id=ws_id,
                slug=clean_slug,
                display_name=display_name.strip(),
                environment=environment,
                marketplace_enforced=ws_enforced,
                owner_subject=org.owner_subject,
            )

    async def list_members(self, *, principal: Principal, org_id: str) -> list[OrganizationMember]:
        await self._require_org_membership(principal=principal, org_id=org_id)
        return await self._repo.list_organization_members(org_id)

    async def update_member_role(
        self,
        *,
        principal: Principal,
        org_id: str,
        external_subject: str,
        role: OrgRole,
    ) -> OrganizationMember:
        _, actor = await self._require_org_membership(
            principal=principal,
            org_id=org_id,
            allowed_roles=frozenset({OrgRole.OWNER, OrgRole.ADMIN}),
        )
        if role == OrgRole.OWNER and actor.role != OrgRole.OWNER:
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message="Only an organization owner may assign the owner role.",
                http_status=403,
            )
        target = await self._repo.get_organization_member(
            org_id=org_id, issuer=principal.issuer, external_subject=external_subject
        )
        if target is not None and target.role == OrgRole.OWNER and actor.role != OrgRole.OWNER:
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message="Only an organization owner may modify another owner.",
                http_status=403,
            )
        return await self._repo.update_member_role(
            org_id=org_id, issuer=principal.issuer, external_subject=external_subject, role=role
        )

    async def remove_member(
        self,
        *,
        principal: Principal,
        org_id: str,
        external_subject: str,
    ) -> None:
        _, actor = await self._require_org_membership(
            principal=principal,
            org_id=org_id,
            allowed_roles=frozenset({OrgRole.OWNER, OrgRole.ADMIN}),
        )
        target = await self._repo.get_organization_member(
            org_id=org_id, issuer=principal.issuer, external_subject=external_subject
        )
        if target is not None and target.role == OrgRole.OWNER and actor.role != OrgRole.OWNER:
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message="Only an organization owner may remove another owner.",
                http_status=403,
            )
        await self._repo.remove_organization_member(
            org_id=org_id, issuer=principal.issuer, external_subject=external_subject
        )

    async def create_invitation(
        self,
        *,
        principal: Principal,
        org_id: str,
        email: str,
        role: OrgRole,
        ttl_hours: int = 72,
    ) -> tuple[OrganizationInvitation, str]:
        org, actor = await self._require_org_membership(
            principal=principal,
            org_id=org_id,
            allowed_roles=frozenset({OrgRole.OWNER, OrgRole.ADMIN}),
        )
        if role == OrgRole.OWNER and actor.role != OrgRole.OWNER:
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message="Only an organization owner can invite another owner.",
                http_status=403,
            )
        async with self._repo.quota_lock(f"seats:{org_id}"):
            workspaces = await self._repo.list_workspaces(org_id)
            enforced = any(w.marketplace_enforced for w in workspaces)
            billing_sub = org.billing_subject_id or org.owner_subject
            snap = (
                await self._repo.get_subscription_snapshot(
                    issuer=principal.issuer, external_subject=billing_sub
                )
                if enforced
                else None
            )
            tier = self._resolve_tier(snap, marketplace_enforced=enforced)
            members = [
                m
                for m in await self._repo.list_organization_members(org_id)
                if m.status == "active"
            ]
            pending_invites = [
                i for i in await self._repo.list_invitations(org_id) if i.status == "pending"
            ]
            self._enforce_quota(tier, "seats", len(members) + len(pending_invites))

            raw_token = f"cbinv_{secrets.token_urlsafe(24)}"
            token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
            now = datetime.now(UTC)
            inv = await self._repo.create_invitation(
                OrganizationInvitation(
                    invite_id=f"inv-{uuid.uuid4().hex[:12]}",
                    org_id=org_id,
                    email=email.strip().lower(),
                    role=role,
                    token_hash=token_hash,
                    invited_by=principal.subject,
                    status="pending",
                    expires_at=now + timedelta(hours=ttl_hours),
                    created_at=now,
                )
            )
            return inv, raw_token

    async def list_invitations(
        self, *, principal: Principal, org_id: str
    ) -> list[OrganizationInvitation]:
        await self._require_org_membership(
            principal=principal,
            org_id=org_id,
            allowed_roles=frozenset({OrgRole.OWNER, OrgRole.ADMIN}),
        )
        return await self._repo.list_invitations(org_id)

    async def revoke_invitation(self, *, principal: Principal, org_id: str, invite_id: str) -> None:
        await self._require_org_membership(
            principal=principal,
            org_id=org_id,
            allowed_roles=frozenset({OrgRole.OWNER, OrgRole.ADMIN}),
        )
        await self._repo.revoke_invitation(org_id=org_id, invite_id=invite_id)

    async def accept_invitation(
        self,
        *,
        issuer: str,
        subject: str,
        email: str | None,
        display_name: str | None,
        raw_token: str,
    ) -> OrganizationMember:
        token_hash = hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()
        return await self._repo.accept_invitation(
            token_hash=token_hash,
            issuer=issuer,
            external_subject=subject,
            email=email,
            display_name=display_name,
        )

    async def list_groups(self, *, principal: Principal, org_id: str) -> list[OrganizationGroup]:
        await self._require_org_membership(principal=principal, org_id=org_id)
        return await self._repo.list_organization_groups(org_id)

    async def upsert_group(
        self,
        *,
        principal: Principal,
        org_id: str,
        group_id: str | None,
        name: str,
        allowed_broker_ids: tuple[str, ...],
        allowed_tenants: tuple[str, ...],
    ) -> OrganizationGroup:
        org, _ = await self._require_org_membership(
            principal=principal,
            org_id=org_id,
            allowed_roles=frozenset({OrgRole.OWNER, OrgRole.ADMIN}),
        )
        workspaces = await self._repo.list_workspaces(org_id)
        enforced = any(w.marketplace_enforced for w in workspaces)
        snap = (
            await self._repo.get_subscription_snapshot(
                issuer=principal.issuer,
                external_subject=org.billing_subject_id or org.owner_subject,
            )
            if enforced
            else None
        )
        tier = self._resolve_tier(snap, marketplace_enforced=enforced)
        self._enforce_feature(tier, "workspace_abac_editor")
        return await self._repo.upsert_organization_group(
            OrganizationGroup(
                group_id=group_id or f"grp-{uuid.uuid4().hex[:10]}",
                org_id=org_id,
                name=name.strip(),
                allowed_broker_ids=allowed_broker_ids,
                allowed_tenants=allowed_tenants,
            )
        )

    async def get_billing_summary(
        self, *, principal: Principal, org_id: str | None = None
    ) -> dict[str, Any]:
        inst = await self._repo.get_installation(principal.installation_id)
        target_org_id = org_id or (
            inst.organization_id if inst else f"org-{principal.installation_id}"
        )
        org = await self._repo.get_organization(target_org_id)
        if org is None and org_id is not None and (inst is None or inst.organization_id != org_id):
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message="Not authorized to inspect billing for this organization.",
                http_status=403,
            )
        if org is not None:
            member = await self._repo.get_organization_member(
                org_id=org.org_id, issuer=principal.issuer, external_subject=principal.subject
            )
            # Session admin roles only apply to the caller's own workspace organization; any
            # other org_id requires real membership (roles come from the caller's workspace).
            own_org = inst is not None and inst.organization_id == org.org_id
            if (
                member is None
                and org.owner_subject != principal.subject
                and (not own_org or principal.roles.isdisjoint(ADMIN_ROLES))
            ):
                raise DomainError(
                    code=ErrorCode.FORBIDDEN,
                    message="Not authorized to inspect billing for this organization.",
                    http_status=403,
                )
        workspaces = await self._repo.list_workspaces(target_org_id)
        billing_sub = (
            (org.billing_subject_id or org.owner_subject)
            if org is not None
            else (inst.owner_subject if inst and inst.owner_subject else principal.subject)
        )
        tier = PlanTier.COMMUNITY
        spec: PlanQuotaSpec = get_plan_spec(tier)
        orgs_used = await self._repo.count_organizations_for_billing_subject(billing_sub)
        members_used = len(await self._repo.list_organization_members(target_org_id))
        brokers_used = len(await self._repo.list_brokers(principal.installation_id))
        agents_used = len(await self._repo.list_iot_agents(principal.installation_id))
        month_start = datetime.now(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        calls_used = await self._repo.count_monthly_audit_calls(
            org_id=target_org_id, since=month_start
        )
        return {
            "org_id": target_org_id,
            "billing_subject_id": billing_sub,
            "plan_tier": tier.value,
            "plan_name": spec.display_name,
            "edition": edition_for_tier(tier).value,
            "upgrade_url": BUSINESS_CONTACT_URL,
            "quotas": {
                "orgs": {"used": orgs_used, "limit": spec.max_orgs},
                "workspaces": {"used": len(workspaces), "limit": spec.max_workspaces},
                "seats": {"used": members_used, "limit": spec.max_seats},
                "brokers": {"used": brokers_used, "limit": spec.max_brokers},
                "iot_agents": {"used": agents_used, "limit": spec.max_iot_agents},
                "monthly_calls": {"used": calls_used, "limit": spec.monthly_call_soft_limit},
            },
            "features": {
                "temporal_and_webhooks": spec.temporal_and_webhooks,
                "team_dual_control": spec.team_dual_control,
                "multi_broker_federation": spec.multi_broker_federation,
                "actuation_preview": spec.actuation_preview,
                "actuation_execute": spec.actuation_execute,
                "workspace_abac_editor": spec.workspace_abac_editor,
                "audit_export": spec.audit_export,
                "external_opa_odrl": spec.external_opa_odrl,
            },
        }
