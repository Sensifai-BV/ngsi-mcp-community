"""Principal identity, scope checks, installation isolation, and unified policy evaluator."""

from __future__ import annotations

from dataclasses import dataclass

from contextbridge.domain.broker import BrokerProfile, resolve_effective_tenant
from contextbridge.domain.errors import DomainError, ErrorCode
from contextbridge.domain.installation import (
    EntitlementOutcome,
    InstallationPermissions,
    SubscriptionSnapshot,
    evaluate_entitlement,
)
from contextbridge.domain.iot_agent import IoTAgentProfile

SCOPE_NGSI_READ = "ngsi:read"
SCOPE_NGSI_WRITE = "ngsi:write"
SCOPE_SDM_READ = "sdm:read"
SCOPE_ADMIN = "contextbridge:admin"

ADMIN_ROLES: frozenset[str] = frozenset({"admin", "owner", SCOPE_ADMIN, "site-admin"})
APPROVER_ROLES: frozenset[str] = ADMIN_ROLES | frozenset({"approver"})
OPERATOR_ROLES: frozenset[str] = APPROVER_ROLES | frozenset({"operator"})
_ORG_ROLE_NAMES: frozenset[str] = frozenset({"viewer", "operator", "approver", "admin", "owner"})


@dataclass(frozen=True)
class ToolPolicySpec:
    """Declarative policy definition binding each MCP tool to its backend gate."""

    name: str
    mode: str
    operation_kind: str
    is_write: bool = False
    destructive: bool = False


TOOL_POLICY_CATALOG: tuple[ToolPolicySpec, ...] = (
    ToolPolicySpec(name="list_brokers", mode="read", operation_kind="discovery"),
    ToolPolicySpec(name="get_broker_capabilities", mode="read", operation_kind="discovery"),
    ToolPolicySpec(name="list_entity_types", mode="read", operation_kind="read"),
    ToolPolicySpec(name="get_entity_type_info", mode="read", operation_kind="read"),
    ToolPolicySpec(name="list_entity_attributes", mode="read", operation_kind="read"),
    ToolPolicySpec(name="get_entity", mode="read", operation_kind="read"),
    ToolPolicySpec(name="query_entities", mode="read", operation_kind="read"),
    ToolPolicySpec(name="query_temporal_entities", mode="read", operation_kind="temporal"),
    ToolPolicySpec(name="list_subscriptions", mode="read", operation_kind="subscription_read"),
    ToolPolicySpec(name="get_subscription", mode="read", operation_kind="subscription_read"),
    ToolPolicySpec(name="get_recent_broker_events", mode="read", operation_kind="webhook_push"),
    ToolPolicySpec(
        name="upsert_entity", mode="write", operation_kind="entity_write", is_write=True
    ),
    ToolPolicySpec(name="patch_entity", mode="write", operation_kind="entity_write", is_write=True),
    ToolPolicySpec(
        name="delete_entity",
        mode="write",
        operation_kind="entity_delete",
        is_write=True,
        destructive=True,
    ),
    ToolPolicySpec(
        name="create_subscription",
        mode="write",
        operation_kind="subscription_write",
        is_write=True,
    ),
    ToolPolicySpec(
        name="delete_subscription",
        mode="write",
        operation_kind="subscription_write",
        is_write=True,
        destructive=True,
    ),
    ToolPolicySpec(name="list_iot_agents", mode="read", operation_kind="discovery"),
    ToolPolicySpec(name="get_iot_agent", mode="read", operation_kind="discovery"),
    ToolPolicySpec(name="get_iot_agent_health", mode="read", operation_kind="discovery"),
    ToolPolicySpec(name="get_iot_agent_capabilities", mode="read", operation_kind="discovery"),
    ToolPolicySpec(name="list_registered_devices", mode="read", operation_kind="read"),
    ToolPolicySpec(name="get_device_details", mode="read", operation_kind="read"),
    ToolPolicySpec(name="get_device_registration", mode="read", operation_kind="read"),
    ToolPolicySpec(name="get_device_entity_mapping", mode="read", operation_kind="read"),
    ToolPolicySpec(name="list_device_attributes", mode="read", operation_kind="read"),
    ToolPolicySpec(name="diagnose_device", mode="read", operation_kind="read"),
    ToolPolicySpec(name="list_device_mappings", mode="read", operation_kind="read"),
    ToolPolicySpec(name="plan_query", mode="read", operation_kind="discovery"),
    ToolPolicySpec(name="get_query_cache_stats", mode="read", operation_kind="discovery"),
    ToolPolicySpec(name="traverse_relationship_graph", mode="read", operation_kind="read"),
    ToolPolicySpec(name="get_asset_hierarchy", mode="read", operation_kind="read"),
    ToolPolicySpec(name="validate_sdm_entity", mode="read", operation_kind="discovery"),
    ToolPolicySpec(name="assist_semantic_query", mode="read", operation_kind="discovery"),
    ToolPolicySpec(name="normalize_entity_provenance", mode="read", operation_kind="read"),
    ToolPolicySpec(name="preview_change_plan", mode="read", operation_kind="read"),
    ToolPolicySpec(name="verify_change_outcome", mode="read", operation_kind="read"),
)


def is_operation_enabled(operation_kind: str, permissions: InstallationPermissions) -> bool:
    """Single source of truth mapping InstallationPermissions to operation gates."""
    mapping = {
        "discovery": True,
        "read": permissions.allow_reads,
        "temporal": permissions.allow_temporal_reads,
        "subscription_read": permissions.allow_subscription_reads,
        "webhook_push": permissions.allow_webhook_push,
        "entity_write": permissions.allow_entity_writes,
        "entity_delete": permissions.allow_entity_deletes,
        "subscription_write": permissions.allow_subscription_writes,
        "actuation_command": permissions.allow_actuation_writes,
    }
    return mapping.get(operation_kind, False)


def evaluate_tool_catalog(permissions: InstallationPermissions) -> list[dict[str, object]]:
    """Derive MCP tool policy state directly from backend authorization rules."""
    write_scope = SCOPE_NGSI_WRITE if permissions.require_write_scope else SCOPE_NGSI_READ
    out: list[dict[str, object]] = []
    for spec in TOOL_POLICY_CATALOG:
        enabled = is_operation_enabled(spec.operation_kind, permissions)
        out.append(
            {
                "name": spec.name,
                "mode": spec.mode,
                "scope": write_scope if spec.is_write else SCOPE_NGSI_READ,
                "enabled": enabled,
                "destructive": spec.destructive,
                "requires_approval": spec.is_write and permissions.require_write_confirmation,
            }
        )
    return out


@dataclass(frozen=True)
class Principal:
    """Verified caller identity derived exclusively from trusted OAuth/OIDC claims."""

    subject: str
    issuer: str
    client_id: str
    installation_id: str
    scopes: frozenset[str]
    allowed_tenants: tuple[str, ...] = ()
    roles: frozenset[str] = frozenset()
    organization: str | None = None
    business_scope: str | None = None


def require_scope(principal: Principal, required_scope: str) -> None:
    """Enforce OAuth scope presence; raises INSUFFICIENT_SCOPE (403)."""
    if required_scope not in principal.scopes:
        raise DomainError(
            code=ErrorCode.INSUFFICIENT_SCOPE,
            message=f"Missing required scope '{required_scope}'.",
            http_status=403,
            details={"required_scope": required_scope},
        )


def require_any_role(
    principal: Principal,
    allowed_roles: frozenset[str],
    *,
    action_label: str,
) -> None:
    """Enforce RBAC role membership on admin/approval operations (fail-closed)."""
    normalized = {r.strip().lower() for r in principal.roles if r and r.strip()}
    allowed_lower = {r.lower() for r in allowed_roles}
    if not (normalized & allowed_lower):
        raise DomainError(
            code=ErrorCode.FORBIDDEN,
            message=f"Caller roles lack permission to {action_label}.",
            http_status=403,
            details={"required_roles": sorted(allowed_roles)},
        )


def authorize_broker_read(
    *,
    principal: Principal,
    broker: BrokerProfile,
    requested_tenant: str | None,
    required_scope: str = SCOPE_NGSI_READ,
    snapshot: SubscriptionSnapshot | None = None,
    marketplace_enforced: bool = False,
    permissions: InstallationPermissions | None = None,
    operation_kind: str = "read",
) -> str | None:
    """Enforce panel permissions, scope, installation isolation, entitlement, and tenant."""
    perms = permissions or InstallationPermissions()
    if operation_kind == "temporal":
        if not perms.allow_temporal_reads or not broker.allow_temporal:
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message="Temporal queries are disabled in panel permissions.",
                http_status=403,
            )
    elif operation_kind == "subscription_read":
        if not perms.allow_subscription_reads:
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message="Subscription inspection is disabled in panel permissions.",
                http_status=403,
            )
    elif operation_kind == "webhook_push":
        if not perms.allow_webhook_push:
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message="Broker push events are disabled in panel permissions.",
                http_status=403,
            )
    elif operation_kind == "read":
        if not perms.allow_reads:
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message="Entity reads are disabled in panel permissions.",
                http_status=403,
            )

    require_scope(principal, required_scope)

    if broker.installation_id != principal.installation_id:
        raise DomainError(
            code=ErrorCode.FORBIDDEN,
            message="Broker profile does not belong to the caller installation.",
            http_status=403,
        )

    if not broker.enabled:
        raise DomainError(
            code=ErrorCode.BROKER_UNAVAILABLE,
            message=f"Broker '{broker.broker_id}' is currently disabled.",
            http_status=503,
        )

    entitlement = evaluate_entitlement(
        snapshot,
        marketplace_enforced=marketplace_enforced,
    )
    if entitlement != EntitlementOutcome.ALLOWED:
        raise DomainError(
            code=ErrorCode.ENTITLEMENT_DENIED,
            message=f"Entitlement check denied: {entitlement.value}.",
            http_status=403,
            details={"entitlement_outcome": entitlement.value},
        )

    return resolve_effective_tenant(
        requested_tenant=requested_tenant,
        principal_tenants=principal.allowed_tenants,
        broker_allowed_tenants=broker.allowed_tenants,
    )


def authorize_iot_agent_read(
    *,
    principal: Principal,
    agent: IoTAgentProfile,
    requested_tenant: str | None,
    required_scope: str = SCOPE_NGSI_READ,
    snapshot: SubscriptionSnapshot | None = None,
    marketplace_enforced: bool = False,
    permissions: InstallationPermissions | None = None,
    operation_kind: str = "read",
) -> str | None:
    """Enforce permissions, scope, isolation, entitlement, and tenant on IoT Agents."""
    perms = permissions or InstallationPermissions()
    if operation_kind == "read" and not perms.allow_reads:
        raise DomainError(
            code=ErrorCode.FORBIDDEN,
            message="Device and entity reads are disabled in panel permissions.",
            http_status=403,
        )

    require_scope(principal, required_scope)

    if agent.installation_id != principal.installation_id:
        raise DomainError(
            code=ErrorCode.FORBIDDEN,
            message="IoT Agent profile does not belong to the caller installation.",
            http_status=403,
        )

    if not agent.enabled:
        raise DomainError(
            code=ErrorCode.BROKER_UNAVAILABLE,
            message=f"IoT Agent '{agent.agent_id}' is currently disabled.",
            http_status=503,
        )

    entitlement = evaluate_entitlement(
        snapshot,
        marketplace_enforced=marketplace_enforced,
    )
    if entitlement != EntitlementOutcome.ALLOWED:
        raise DomainError(
            code=ErrorCode.ENTITLEMENT_DENIED,
            message=f"Entitlement check denied: {entitlement.value}.",
            http_status=403,
            details={"entitlement_outcome": entitlement.value},
        )

    return resolve_effective_tenant(
        requested_tenant=requested_tenant,
        principal_tenants=principal.allowed_tenants,
        broker_allowed_tenants=agent.allowed_tenants,
    )


def authorize_broker_write(
    *,
    principal: Principal,
    broker: BrokerProfile,
    requested_tenant: str | None,
    confirm: bool = False,
    permissions: InstallationPermissions | None = None,
    write_kind: str = "entity_write",
    snapshot: SubscriptionSnapshot | None = None,
    marketplace_enforced: bool = False,
) -> str | None:
    """Fail-closed write gate controlled by panel permissions, scope, and tenant isolation.

    Note: Caller-supplied ``confirm=True`` is never accepted as proof of human approval;
    human approval verification is enforced separately by cryptographic DB transaction
    in ``ContextBridgeService``.
    """
    del confirm
    perms = permissions or InstallationPermissions()

    # When the caller carries an organization role, it must be operator or higher: an org viewer
    # whose IdP token happens to hold ngsi:write must not mutate broker state. Legacy single-tenant
    # tokens without any organization role keep the scope-based gate below.
    org_roles = {r.strip().lower() for r in principal.roles} & _ORG_ROLE_NAMES
    if org_roles and not org_roles & {r.lower() for r in OPERATOR_ROLES}:
        raise DomainError(
            code=ErrorCode.FORBIDDEN,
            message="Organization viewers cannot write to brokers; an operator role is required.",
            http_status=403,
            details={"required_roles": sorted(OPERATOR_ROLES)},
        )

    if write_kind == "entity_delete":
        if not perms.allow_entity_deletes:
            raise DomainError(
                code=ErrorCode.READ_ONLY_ENFORCED,
                message="Entity deletion is disabled in the installation panel permissions.",
                http_status=403,
            )
        if not broker.allow_deletes:
            raise DomainError(
                code=ErrorCode.READ_ONLY_ENFORCED,
                message=f"Broker '{broker.broker_id}' has entity deletion disabled.",
                http_status=403,
            )
    elif write_kind == "subscription_write":
        if not perms.allow_subscription_writes:
            raise DomainError(
                code=ErrorCode.READ_ONLY_ENFORCED,
                message="Subscription writes are disabled in the installation panel permissions.",
                http_status=403,
            )
        if not broker.allow_subscription_writes:
            raise DomainError(
                code=ErrorCode.READ_ONLY_ENFORCED,
                message=f"Broker '{broker.broker_id}' has subscription writes disabled.",
                http_status=403,
            )
    elif write_kind == "actuation_command":
        if not perms.allow_actuation_writes:
            raise DomainError(
                code=ErrorCode.READ_ONLY_ENFORCED,
                message="Device actuation commands are disabled in installation panel permissions.",
                http_status=403,
            )
        if not broker.allow_writes:
            raise DomainError(
                code=ErrorCode.READ_ONLY_ENFORCED,
                message=f"Broker '{broker.broker_id}' has writes/actuation disabled.",
                http_status=403,
            )
    else:
        if not perms.allow_entity_writes:
            raise DomainError(
                code=ErrorCode.READ_ONLY_ENFORCED,
                message="Entity writes are disabled in the installation panel permissions.",
                http_status=403,
            )
        if not broker.allow_writes:
            raise DomainError(
                code=ErrorCode.READ_ONLY_ENFORCED,
                message=f"Broker '{broker.broker_id}' is configured as read-only.",
                http_status=403,
            )

    required_scope = SCOPE_NGSI_WRITE if perms.require_write_scope else SCOPE_NGSI_READ
    return authorize_broker_read(
        principal=principal,
        broker=broker,
        requested_tenant=requested_tenant,
        required_scope=required_scope,
        snapshot=snapshot,
        marketplace_enforced=marketplace_enforced,
        permissions=perms,
        operation_kind="write",
    )
