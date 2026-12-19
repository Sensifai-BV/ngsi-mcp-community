"""Phase 2 tests: Query Planner (P2-001), Federation (P2-002), Events, and Cache (P2-006)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from contextbridge.adapters.outbound.ngsi_ld import OrionLdAdapter
from contextbridge.adapters.outbound.postgres import InMemoryRepository
from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter
from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
from contextbridge.application import ContextBridgeService
from contextbridge.domain import (
    AggregationMethod,
    BrokerCapabilities,
    BrokerNotificationEvent,
    BrokerProfile,
    BrokerVendor,
    CapabilitySupport,
    IoTAgentProfile,
    IoTAgentProtocol,
    ProjectionFormat,
    QueryTargetKind,
    TemporalEntityQuery,
    TemporalRelation,
    plan_entity_query,
    plan_temporal_query,
)
from contextbridge.infrastructure.logging import StructlogAuditAdapter


def test_query_planner_handles_vendor_capabilities_and_iot_enrichment() -> None:
    orion_ld = BrokerProfile(
        broker_id="b-ld",
        installation_id="inst-1",
        display_name="Orion LD",
        vendor=BrokerVendor.ORION_LD,
        base_url="https://ld.example.eu",
        allowed_tenants=(),
        allowed_context_urls=(),
        capabilities=BrokerCapabilities(
            spec_level="NGSI-LD",
            concise_option=CapabilitySupport.SUPPORTED,
            geo_queries=CapabilitySupport.SUPPORTED,
            scope_q=CapabilitySupport.SUPPORTED,
            temporal_api=CapabilitySupport.UNSUPPORTED,
        ),
    )
    orion_v2_no_ql = BrokerProfile(
        broker_id="b-v2",
        installation_id="inst-1",
        display_name="Orion v2",
        vendor=BrokerVendor.ORION_V2,
        base_url="https://v2.example.eu",
        allowed_tenants=(),
        allowed_context_urls=(),
        capabilities=BrokerCapabilities(
            spec_level="NGSI-v2",
            concise_option=CapabilitySupport.UNSUPPORTED,
            scope_q=CapabilitySupport.UNSUPPORTED,
            temporal_api=CapabilitySupport.UNSUPPORTED,
        ),
    )
    scorpio_temp = BrokerProfile(
        broker_id="b-scorpio",
        installation_id="inst-1",
        display_name="Scorpio",
        vendor=BrokerVendor.SCORPIO,
        base_url="https://scorpio.example.eu",
        allowed_tenants=(),
        allowed_context_urls=(),
        capabilities=BrokerCapabilities(
            spec_level="NGSI-LD",
            temporal_api=CapabilitySupport.SUPPORTED,
        ),
    )
    iota = IoTAgentProfile(
        agent_id="iota-1",
        installation_id="inst-1",
        display_name="JSON Agent",
        protocol=IoTAgentProtocol.JSON,
        base_url="https://iota.example.eu",
        broker_id="b-v2",
    )

    plan_concise = plan_entity_query(
        brokers=(orion_ld, orion_v2_no_ql),
        query_entity_type="Sensor",
        projection=ProjectionFormat.CONCISE,
        iot_agents=(iota,),
    )
    assert plan_concise.fallback_applied is True
    v2_steps = [s for s in plan_concise.steps if s.target_id == "b-v2"]
    assert v2_steps[0].effective_projection == ProjectionFormat.KEY_VALUES.value
    assert any(s.target_kind == QueryTargetKind.IOT_AGENT for s in plan_concise.steps)

    plan_scoped = plan_entity_query(
        brokers=(orion_ld, orion_v2_no_ql),
        has_scope_filter=True,
    )
    assert "b-v2" in plan_scoped.skipped_targets
    assert [s.target_id for s in plan_scoped.steps] == ["b-ld"]

    t_plan = plan_temporal_query(
        TemporalEntityQuery(
            broker_id="b-scorpio",
            entity_type="Sensor",
            timerel=TemporalRelation.AFTER,
            time_at="2026-12-01T00:00:00Z",
            aggr_methods=(AggregationMethod.AVG,),
        ),
        brokers=(orion_ld, orion_v2_no_ql, scorpio_temp),
    )
    assert [s.target_id for s in t_plan.steps] == ["b-scorpio"]
    assert t_plan.skipped_targets["b-ld"] == "native_temporal_api_unsupported"
    assert t_plan.skipped_targets["b-v2"] == "quantumleap_temporal_base_url_not_configured"


@pytest.mark.asyncio
async def test_event_filtering_and_mcp_revision_metadata() -> None:
    from contextbridge.adapters.inbound.mcp.server import create_mcp_server

    repo = InMemoryRepository()
    # Broker-less event listing only reads brokers the caller is authorized for.
    await repo.upsert_broker(
        BrokerProfile(
            broker_id="b-1",
            installation_id="inst-1",
            display_name="Factory broker",
            vendor=BrokerVendor.ORION_LD,
            base_url="https://factory.example.eu",
            allowed_tenants=("factory",),
            allowed_context_urls=(),
            capabilities=BrokerCapabilities(spec_level="NGSI-LD"),
        )
    )
    now = datetime.now(UTC)
    await repo.append_broker_event(
        BrokerNotificationEvent(
            event_id="ev-old",
            installation_id="inst-1",
            broker_id="b-1",
            tenant="factory",
            subscription_id="sub-1",
            notified_at=now - timedelta(hours=2),
            received_at=now - timedelta(hours=2),
            entity_ids=("urn:ngsi-ld:Pump:1",),
            entity_types=("Pump",),
            payload={"id": "ev-old"},
        )
    )
    await repo.append_broker_event(
        BrokerNotificationEvent(
            event_id="ev-new",
            installation_id="inst-1",
            broker_id="b-1",
            tenant="factory",
            subscription_id="sub-1",
            notified_at=now,
            received_at=now,
            entity_ids=("urn:ngsi-ld:Valve:2",),
            entity_types=("Valve",),
            payload={"id": "ev-new"},
        )
    )
    service = ContextBridgeService(
        repository=repo,
        secret_store=EnvSecretStoreAdapter(),
        sdm_port=OfflineSmartDataModelsAdapter(),
        audit=StructlogAuditAdapter(),
        adapters={BrokerVendor.ORION_LD: OrionLdAdapter()},
    )
    mcp = create_mcp_server(
        service=service,
        sdm_port=OfflineSmartDataModelsAdapter(),
        default_installation_id="inst-1",
        allow_stdio_local=True,
        subscription_bus=None,
    )
    raw = await mcp.call_tool(
        "get_recent_broker_events",
        {
            "entity_type": "Valve",
            "since": (now - timedelta(minutes=10)).isoformat(),
        },
    )
    data = json.loads(raw.content[0].text)
    assert data["delivery_mode"] == "polling_fallback"
    assert [e["event_id"] for e in data["events"]] == ["ev-new"]
