"""Community Edition plan limits and feature gates."""

from __future__ import annotations

import pytest

from contextbridge.domain import (
    BUSINESS_CONTACT_URL,
    Edition,
    EntitlementOutcome,
    PlanTier,
    check_feature_entitlement,
    check_quota_entitlement,
    edition_for_tier,
    get_plan_spec,
)


def test_community_plan_limits() -> None:
    spec = get_plan_spec(PlanTier.COMMUNITY)
    assert (spec.max_orgs, spec.max_workspaces, spec.max_seats) == (1, 1, 5)
    assert (spec.max_brokers, spec.max_iot_agents) == (3, 1)
    assert spec.monthly_call_soft_limit is None
    assert spec.audit_retention_days == 30
    assert edition_for_tier(PlanTier.COMMUNITY) == Edition.COMMUNITY
    assert BUSINESS_CONTACT_URL == "https://sensifai.com/en/contact"


@pytest.mark.parametrize(
    ("resource", "used", "expected"),
    [
        ("brokers", 2, EntitlementOutcome.ALLOWED),
        ("brokers", 3, EntitlementOutcome.DENIED_INSUFFICIENT_QUOTA),
        ("seats", 5, EntitlementOutcome.DENIED_INSUFFICIENT_QUOTA),
        ("orgs", 1, EntitlementOutcome.DENIED_INSUFFICIENT_QUOTA),
        ("iot_agents", 0, EntitlementOutcome.ALLOWED),
        ("monthly_calls", 10_000_000, EntitlementOutcome.ALLOWED),
    ],
)
def test_community_quotas(resource: str, used: int, expected: EntitlementOutcome) -> None:
    assert check_quota_entitlement(PlanTier.COMMUNITY, resource, used) == expected


def test_temporal_and_webhooks_included_business_features_not() -> None:
    for feature in ("temporal", "webhook_push", "query_temporal_entities"):
        assert check_feature_entitlement(PlanTier.COMMUNITY, feature) == EntitlementOutcome.ALLOWED
    for feature in ("multi_broker_federation", "workspace_abac_editor", "audit_export"):
        assert (
            check_feature_entitlement(PlanTier.COMMUNITY, feature)
            == EntitlementOutcome.DENIED_FEATURE_NOT_INCLUDED
        )
