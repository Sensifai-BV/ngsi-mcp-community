"""Security tests verifying unified backend policy enforcement and catalog parity (P0-005)."""

from __future__ import annotations

import httpx
import pytest

from contextbridge.adapters.outbound.ngsi_ld import OrionLdAdapter
from contextbridge.adapters.outbound.postgres import InMemoryRepository
from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter
from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
from contextbridge.application import ContextBridgeService
from contextbridge.domain import (
    BrokerProfile,
    BrokerVendor,
    DomainError,
    EntityQuery,
    ErrorCode,
    InstallationPermissions,
    Principal,
    TemporalEntityQuery,
    TemporalRelation,
    evaluate_tool_catalog,
)
from contextbridge.infrastructure.logging import StructlogAuditAdapter


async def test_unified_backend_policy_enforces_every_panel_toggle_directly() -> None:
    def ok_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/version"):
            return httpx.Response(200, json={"orionld version": "1.13.0"})
        return httpx.Response(200, json=[])

    repo = InMemoryRepository()
    await repo.upsert_broker(
        BrokerProfile(
            broker_id="b-uni",
            installation_id="inst-uni",
            display_name="Unified Policy Broker",
            vendor=BrokerVendor.ORION_LD,
            base_url="https://orion.customer.eu",
            allowed_tenants=(),
            allowed_context_urls=(),
            allow_writes=True,
            allow_deletes=True,
            allow_subscription_writes=True,
            allow_temporal=True,
        )
    )
    service = ContextBridgeService(
        repository=repo,
        secret_store=EnvSecretStoreAdapter(),
        sdm_port=OfflineSmartDataModelsAdapter(),
        audit=StructlogAuditAdapter(),
        adapters={BrokerVendor.ORION_LD: OrionLdAdapter(transport=httpx.MockTransport(ok_handler))},
    )
    principal = Principal(
        subject="uni-caller",
        issuer="local",
        client_id="cli",
        installation_id="inst-uni",
        scopes=frozenset({"ngsi:read", "ngsi:write"}),
    )

    # Disabling allow_reads blocks query_entities directly on backend & matches tool catalog
    locked_perms = InstallationPermissions(
        allow_reads=False,
        allow_temporal_reads=False,
        allow_subscription_reads=False,
        allow_webhook_push=False,
    )
    await repo.update_installation_permissions("inst-uni", locked_perms)
    cat = {t["name"]: t for t in evaluate_tool_catalog(locked_perms)}
    assert cat["query_entities"]["enabled"] is False
    assert cat["query_temporal_entities"]["enabled"] is False
    assert cat["list_subscriptions"]["enabled"] is False
    assert cat["get_recent_broker_events"]["enabled"] is False

    with pytest.raises(DomainError) as exc_read:
        await service.query_entities(
            principal=principal, query=EntityQuery(broker_id="b-uni", entity_type="Sensor")
        )
    assert exc_read.value.code == ErrorCode.FORBIDDEN

    with pytest.raises(DomainError) as exc_temp:
        await service.query_temporal_entities(
            principal=principal,
            query=TemporalEntityQuery(
                broker_id="b-uni",
                entity_type="Sensor",
                timerel=TemporalRelation.AFTER,
                time_at="2026-01-01T00:00:00Z",
            ),
        )
    assert exc_temp.value.code == ErrorCode.FORBIDDEN

    with pytest.raises(DomainError) as exc_sub:
        await service.list_subscriptions(principal=principal, broker_id="b-uni")
    assert exc_sub.value.code == ErrorCode.FORBIDDEN

    with pytest.raises(DomainError) as exc_ev:
        await service.list_broker_events(principal=principal, broker_id="b-uni")
    assert exc_ev.value.code == ErrorCode.FORBIDDEN
