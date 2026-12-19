"""Community Edition plan: resource limits and feature gates.

The source-available Community Edition (BSL 1.1) runs a single plan. Capabilities that belong to the
commercial Business Edition (hosted by Sensifai or self-hosted under license) are not part of
this codebase; the flags below stay ``False`` so callers can explain the upgrade path.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from contextbridge.domain.installation import EntitlementOutcome


class Edition(StrEnum):
    """Distribution editions: source-available Community and commercial Business."""

    COMMUNITY = "community"
    BUSINESS = "business"


# Where to obtain the Business Edition (Sensifai-hosted or self-hosted license).
BUSINESS_CONTACT_URL = "https://sensifai.com/en/contact"


class PlanTier(StrEnum):
    """The plan this installation runs. The Community Edition has exactly one."""

    COMMUNITY = "community"


@dataclass(frozen=True)
class PlanQuotaSpec:
    """Resource limits (``None`` = unlimited) and feature flags of a plan."""

    tier: PlanTier
    display_name: str
    monthly_price_cents: int | None
    max_orgs: int | None
    max_workspaces: int | None
    max_seats: int | None
    max_brokers: int | None
    max_iot_agents: int | None
    monthly_call_soft_limit: int | None
    audit_retention_days: int
    temporal_and_webhooks: bool
    team_dual_control: bool
    multi_broker_federation: bool
    actuation_preview: bool
    actuation_execute: bool
    workspace_abac_editor: bool
    audit_export: bool
    external_opa_odrl: bool
    require_distinct_approver_default: bool


COMMUNITY_PLAN = PlanQuotaSpec(
    tier=PlanTier.COMMUNITY,
    display_name="Community",
    monthly_price_cents=0,
    max_orgs=1,
    max_workspaces=1,
    max_seats=5,
    max_brokers=3,
    max_iot_agents=1,
    monthly_call_soft_limit=None,
    audit_retention_days=30,
    temporal_and_webhooks=True,
    # Business Edition capabilities (not included in this codebase):
    team_dual_control=False,
    multi_broker_federation=False,
    actuation_preview=False,
    actuation_execute=False,
    workspace_abac_editor=False,
    audit_export=False,
    external_opa_odrl=False,
    require_distinct_approver_default=False,
)

PLAN_SPEC_CATALOG: dict[PlanTier, PlanQuotaSpec] = {PlanTier.COMMUNITY: COMMUNITY_PLAN}

_FEATURE_ATTR_MAP: dict[str, str] = {
    "temporal": "temporal_and_webhooks",
    "webhook_push": "temporal_and_webhooks",
    "query_temporal_entities": "temporal_and_webhooks",
    "multi_broker_federation": "multi_broker_federation",
    "workspace_abac_editor": "workspace_abac_editor",
    "audit_export": "audit_export",
    "external_opa_odrl": "external_opa_odrl",
}

_QUOTA_ATTR_MAP: dict[str, str] = {
    "orgs": "max_orgs",
    "workspaces": "max_workspaces",
    "seats": "max_seats",
    "brokers": "max_brokers",
    "iot_agents": "max_iot_agents",
    "monthly_calls": "monthly_call_soft_limit",
}


def edition_for_tier(tier: PlanTier) -> Edition:
    """This codebase always runs the Community Edition."""
    return Edition.COMMUNITY


def get_plan_spec(tier: PlanTier = PlanTier.COMMUNITY) -> PlanQuotaSpec:
    """Return the limits and feature flags of a plan."""
    return PLAN_SPEC_CATALOG[tier]


def check_feature_entitlement(tier: PlanTier, feature: str) -> EntitlementOutcome:
    """Whether the plan includes a capability."""
    attr = _FEATURE_ATTR_MAP.get(feature)
    if attr is None:
        return EntitlementOutcome.ALLOWED
    if bool(getattr(PLAN_SPEC_CATALOG[tier], attr)):
        return EntitlementOutcome.ALLOWED
    return EntitlementOutcome.DENIED_FEATURE_NOT_INCLUDED


def check_quota_entitlement(
    tier: PlanTier,
    resource: str,
    current_count: int,
) -> EntitlementOutcome:
    """Whether adding one more unit of a resource stays within the plan's limit."""
    attr = _QUOTA_ATTR_MAP.get(resource)
    if attr is None:
        return EntitlementOutcome.ALLOWED
    limit: int | None = getattr(PLAN_SPEC_CATALOG[tier], attr)
    if limit is None:
        return EntitlementOutcome.ALLOWED
    if current_count >= limit:
        return EntitlementOutcome.DENIED_INSUFFICIENT_QUOTA
    return EntitlementOutcome.ALLOWED
