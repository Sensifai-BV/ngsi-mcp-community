"""Installation, subscription snapshot, and deterministic entitlement policy."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


class EntitlementOutcome(StrEnum):
    """Explicit authorization outcomes for Marketplace entitlement checks."""

    ALLOWED = "ALLOWED"
    DENIED_NO_ENTITLEMENT = "DENIED_NO_ENTITLEMENT"
    DENIED_FEATURE_NOT_INCLUDED = "DENIED_FEATURE_NOT_INCLUDED"
    DENIED_INSUFFICIENT_QUOTA = "DENIED_INSUFFICIENT_QUOTA"
    DENIED_STALE_STATE = "DENIED_STALE_STATE"
    DENIED_POLICY = "DENIED_POLICY"
    DENIED_UNKNOWN_STATUS = "DENIED_UNKNOWN_STATUS"


ACTIVE_SUBSCRIPTION_STATUSES = frozenset({"active", "trialing"})
DEPLETED_BALANCE_STATUSES = frozenset({"depleted"})
PREPAID_PRICE_MODEL_TYPES = frozenset({"pay_as_go", "tier_pay_as_go"})
INACTIVE_KNOWN_STATUSES = frozenset(
    {"past_due", "unpaid", "canceled", "incomplete_expired", "incomplete", "paused", "depleted"}
)


@dataclass(frozen=True)
class SubscriptionSnapshot:
    """Local synchronized view of a customer's Marketplace subscription."""

    subject_id: str
    application_id: str
    status: str
    price_model_type: str | None
    as_of: datetime
    source_event_id: str | None = None
    subscription_id: str | None = None
    price_model_id: str | None = None
    price_model_name: str | None = None


@dataclass(frozen=True)
class InstallationPermissions:
    """Panel-managed MCP permission flags per installation (safe read-only defaults)."""

    allow_reads: bool = True
    allow_temporal_reads: bool = True
    allow_subscription_reads: bool = True
    allow_webhook_push: bool = True
    allow_entity_writes: bool = False
    allow_entity_deletes: bool = False
    allow_subscription_writes: bool = False
    allow_actuation_writes: bool = False
    require_write_confirmation: bool = True
    require_write_scope: bool = True

    @property
    def is_read_only(self) -> bool:
        return not (
            self.allow_entity_writes
            or self.allow_entity_deletes
            or self.allow_subscription_writes
            or self.allow_actuation_writes
        )


@dataclass(frozen=True)
class Installation:
    """Isolated customer workspace (`installation`) owned by an Organization."""

    installation_id: str
    display_name: str
    owner_subject: str | None = None
    marketplace_enforced: bool = False
    permissions: InstallationPermissions = InstallationPermissions()
    organization_id: str = "org-default"
    slug: str = "default"
    environment: str = "production"
    abac_rules_json: list[dict[str, Any]] | None = None


def evaluate_entitlement(
    snapshot: SubscriptionSnapshot | None,
    *,
    now: datetime | None = None,
    max_staleness_seconds: int = 86_400,
    marketplace_enforced: bool = False,
) -> EntitlementOutcome:
    """Deterministic entitlement evaluation over local subscription snapshot.

    - Customer-managed self-hosted deployments with ``marketplace_enforced=False`` allow
      read operations without requiring a Marketplace subscription row.
    - When ``marketplace_enforced=True``, status is evaluated strictly: never infer access
      from row existence or coerce unknown status values to active.
    """
    if not marketplace_enforced:
        return EntitlementOutcome.ALLOWED

    if snapshot is None:
        return EntitlementOutcome.DENIED_NO_ENTITLEMENT

    if snapshot.status in DEPLETED_BALANCE_STATUSES or (
        snapshot.status == "past_due" and snapshot.price_model_type in PREPAID_PRICE_MODEL_TYPES
    ):
        return EntitlementOutcome.DENIED_INSUFFICIENT_QUOTA

    if snapshot.status in INACTIVE_KNOWN_STATUSES:
        return EntitlementOutcome.DENIED_NO_ENTITLEMENT

    if snapshot.status not in ACTIVE_SUBSCRIPTION_STATUSES:
        return EntitlementOutcome.DENIED_UNKNOWN_STATUS

    current = now or datetime.now(UTC)
    as_of = snapshot.as_of if snapshot.as_of.tzinfo else snapshot.as_of.replace(tzinfo=UTC)
    if (current - as_of).total_seconds() > max_staleness_seconds:
        return EntitlementOutcome.DENIED_STALE_STATE

    return EntitlementOutcome.ALLOWED
