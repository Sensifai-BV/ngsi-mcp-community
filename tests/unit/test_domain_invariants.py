"""Unit tests for pure domain invariants, zero-external-import rule, and entitlement logic."""

from __future__ import annotations

import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from contextbridge.domain import (
    AggregationMethod,
    BrokerAuthMode,
    BrokerCapabilities,
    BrokerProfile,
    BrokerVendor,
    CapabilitySupport,
    DomainError,
    EntitlementOutcome,
    EntityQuery,
    ErrorCode,
    InstallationPermissions,
    Principal,
    ProjectionFormat,
    SubscriptionSnapshot,
    TemporalEntityQuery,
    TemporalRelation,
    authorize_broker_read,
    authorize_broker_write,
    evaluate_entitlement,
    evaluate_tool_catalog,
    resolve_effective_tenant,
    validate_lon_lat_pair,
)


def test_domain_package_has_no_external_dependencies() -> None:
    """Domain layer must depend strictly on the Python standard library."""
    domain_dir = Path(__file__).resolve().parents[2] / "src" / "contextbridge" / "domain"
    forbidden_roots = {
        "fastapi",
        "starlette",
        "mcp",
        "httpx",
        "httpx2",
        "sqlalchemy",
        "alembic",
        "pyld",
        "jwt",
        "pydantic",
        "structlog",
        "opentelemetry",
    }
    for py_file in sorted(domain_dir.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden_roots, py_file.name
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in forbidden_roots, py_file.name


def test_entity_query_bounds_and_mutually_exclusive_pick_omit() -> None:
    # Unfiltered limit > 20 must fail
    with pytest.raises(DomainError) as exc_info:
        EntityQuery(broker_id="b1", limit=50)
    assert exc_info.value.code == ErrorCode.VALIDATION_FAILED

    # Filtered limit up to 100 succeeds
    q_ok = EntityQuery(broker_id="b1", entity_type="WeatherObserved", limit=100)
    assert q_ok.limit == 100
    assert q_ok.projection == ProjectionFormat.CONCISE

    # Limit > 100 rejected even with filter
    with pytest.raises(DomainError):
        EntityQuery(broker_id="b1", entity_type="WeatherObserved", limit=101)

    # pick + omit mutually exclusive
    with pytest.raises(DomainError):
        EntityQuery(
            broker_id="b1",
            entity_type="WeatherObserved",
            pick=("temperature",),
            omit=("humidity",),
        )


def test_geo_validation_enforces_lon_lat_ordering() -> None:
    validate_lon_lat_pair(13.405, 52.52)  # Berlin [lon, lat]
    with pytest.raises(DomainError):
        validate_lon_lat_pair(181.0, 52.52)
    with pytest.raises(DomainError):
        validate_lon_lat_pair(13.405, 95.0)


def test_tenant_isolation_and_cross_installation_denied() -> None:
    assert (
        resolve_effective_tenant(
            requested_tenant=None,
            principal_tenants=("eu-de",),
            broker_allowed_tenants=("eu-de", "eu-fr"),
        )
        == "eu-de"
    )

    assert (
        resolve_effective_tenant(
            requested_tenant="eu-fr",
            principal_tenants=(),
            broker_allowed_tenants=("eu-de", "eu-fr"),
        )
        == "eu-fr"
    )

    with pytest.raises(DomainError) as exc_tenant:
        resolve_effective_tenant(
            requested_tenant="eu-fr",
            principal_tenants=("eu-de",),
            broker_allowed_tenants=("eu-de", "eu-fr"),
        )
    assert exc_tenant.value.code == ErrorCode.TENANT_ACCESS_DENIED
    assert exc_tenant.value.http_status == 403

    broker = BrokerProfile(
        broker_id="b1",
        installation_id="inst-a",
        display_name="Berlin Orion",
        vendor=BrokerVendor.ORION_LD,
        base_url="http://127.0.0.1:1026",
        allowed_tenants=("eu-de",),
        allowed_context_urls=(),
        auth_mode=BrokerAuthMode.NONE,
        capabilities=BrokerCapabilities(
            spec_level="1.8",
            concise_option=CapabilitySupport.SUPPORTED,
        ),
    )
    principal_other = Principal(
        subject="user-1",
        issuer="https://issuer.example",
        client_id="client-1",
        installation_id="inst-b",
        scopes=frozenset({"ngsi:read"}),
        allowed_tenants=("eu-de",),
    )
    with pytest.raises(DomainError) as exc_inst:
        authorize_broker_read(
            principal=principal_other,
            broker=broker,
            requested_tenant="eu-de",
        )
    assert exc_inst.value.code == ErrorCode.FORBIDDEN
    assert exc_inst.value.http_status == 403


def test_entitlement_evaluation_fail_closed_states() -> None:
    now = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)

    # Self-hosted without marketplace enforcement allows without snapshot
    assert (
        evaluate_entitlement(None, now=now, marketplace_enforced=False)
        == EntitlementOutcome.ALLOWED
    )

    # Enforced mode fails closed on missing, inactive, unknown, and stale snapshots
    assert (
        evaluate_entitlement(None, now=now, marketplace_enforced=True)
        == EntitlementOutcome.DENIED_NO_ENTITLEMENT
    )

    for status in ("active", "trialing"):
        snap = SubscriptionSnapshot(
            subject_id="sub-1",
            application_id="app-1",
            status=status,
            price_model_type="tier_flat",
            as_of=now - timedelta(hours=1),
        )
        assert (
            evaluate_entitlement(snap, now=now, marketplace_enforced=True)
            == EntitlementOutcome.ALLOWED
        )

    for inactive in ("past_due", "unpaid", "canceled", "paused", "incomplete"):
        snap = SubscriptionSnapshot(
            subject_id="sub-1",
            application_id="app-1",
            status=inactive,
            price_model_type="tier_flat",
            as_of=now,
        )
        assert (
            evaluate_entitlement(snap, now=now, marketplace_enforced=True)
            == EntitlementOutcome.DENIED_NO_ENTITLEMENT
        )

    unknown = SubscriptionSnapshot(
        subject_id="sub-1",
        application_id="app-1",
        status="pending_magic_new_status",
        price_model_type="tier_flat",
        as_of=now,
    )
    assert (
        evaluate_entitlement(unknown, now=now, marketplace_enforced=True)
        == EntitlementOutcome.DENIED_UNKNOWN_STATUS
    )

    stale = SubscriptionSnapshot(
        subject_id="sub-1",
        application_id="app-1",
        status="active",
        price_model_type="tier_flat",
        as_of=now - timedelta(hours=25),
    )
    assert (
        evaluate_entitlement(stale, now=now, marketplace_enforced=True)
        == EntitlementOutcome.DENIED_STALE_STATE
    )


def test_default_read_only_policy_invariant_and_catalog() -> None:
    perms = InstallationPermissions()
    assert perms.is_read_only is True
    catalog = {entry["name"]: entry for entry in evaluate_tool_catalog(perms)}
    assert len(catalog) == 36
    assert catalog["query_entities"]["enabled"] is True
    assert catalog["upsert_entity"]["enabled"] is False
    assert catalog["upsert_entity"]["requires_approval"] is True
    assert catalog["delete_entity"]["destructive"] is True

    principal = Principal(
        subject="sub-1",
        issuer="https://auth.sensifai.com/oidc",
        client_id="cli",
        installation_id="inst-1",
        scopes=frozenset({"ngsi:read", "ngsi:write"}),
    )
    broker = BrokerProfile(
        broker_id="b1",
        installation_id="inst-1",
        display_name="B1",
        vendor=BrokerVendor.ORION_LD,
        base_url="https://orion.eu",
        allowed_tenants=(),
        allowed_context_urls=(),
        allow_writes=True,
        allow_deletes=True,
        allow_subscription_writes=True,
    )
    for kind in ("entity_write", "entity_delete", "subscription_write"):
        with pytest.raises(DomainError) as exc_info:
            authorize_broker_write(
                principal=principal,
                broker=broker,
                requested_tenant=None,
                permissions=perms,
                write_kind=kind,
            )
        assert exc_info.value.code == ErrorCode.READ_ONLY_ENFORCED
        assert exc_info.value.http_status == 403


def test_temporal_query_validation_invariants() -> None:
    with pytest.raises(DomainError) as exc_empty:
        TemporalEntityQuery(broker_id="b1")
    assert exc_empty.value.code == ErrorCode.VALIDATION_FAILED

    with pytest.raises(DomainError) as exc_between:
        TemporalEntityQuery(
            broker_id="b1",
            entity_type="WeatherObserved",
            timerel=TemporalRelation.BETWEEN,
            time_at="2026-01-01T00:00:00Z",
        )
    assert exc_between.value.code == ErrorCode.VALIDATION_FAILED

    with pytest.raises(DomainError) as exc_iso:
        TemporalEntityQuery(
            broker_id="b1",
            entity_type="WeatherObserved",
            timerel=TemporalRelation.AFTER,
            time_at="not-a-timestamp",
        )
    assert exc_iso.value.code == ErrorCode.VALIDATION_FAILED

    with pytest.raises(DomainError) as exc_dur:
        TemporalEntityQuery(
            broker_id="b1",
            entity_type="WeatherObserved",
            aggr_period_duration="PT1H",
        )
    assert exc_dur.value.code == ErrorCode.VALIDATION_FAILED

    valid = TemporalEntityQuery(
        broker_id="b1",
        entity_type="WeatherObserved",
        timerel=TemporalRelation.AFTER,
        time_at="2026-01-01T00:00:00Z",
        last_n=10,
        aggr_methods=(AggregationMethod.AVG,),
        aggr_period_duration="PT1H",
    )
    assert valid.last_n == 10
