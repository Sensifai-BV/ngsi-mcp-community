"""Live temporal integration tests (QuantumLeap 1.0.0 + TimescaleDB)."""

from __future__ import annotations

import asyncio
import os
import uuid

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from contextbridge.adapters.outbound.ngsi_ld import OrionLdAdapter, OrionV2Adapter, ScorpioAdapter
from contextbridge.adapters.outbound.postgres import PostgresRepository
from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter
from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
from contextbridge.application import ContextBridgeService
from contextbridge.domain import (
    SCOPE_NGSI_READ,
    AggregationMethod,
    BrokerCapabilities,
    BrokerProfile,
    BrokerVendor,
    CapabilitySupport,
    Installation,
    Principal,
    TemporalEntityQuery,
    TemporalRelation,
)
from contextbridge.infrastructure.logging import StructlogAuditAdapter

LIVE_ENABLED = os.getenv("CONTEXTBRIDGE_RUN_LIVE_INTEGRATION", "0") == "1"
DB_URL = os.getenv(
    "CONTEXTBRIDGE_TEST_DATABASE_URL",
    "postgresql+asyncpg://contextbridge:contextbridge_dev_pw@127.0.0.1:15432/contextbridge",
)
QL_URL = os.getenv("CONTEXTBRIDGE_TEST_QUANTUMLEAP_URL", "http://127.0.0.1:18668")
ORION_V2_URL = os.getenv("CONTEXTBRIDGE_TEST_ORION_V2_URL", "http://127.0.0.1:11027")
SCORPIO_URL = os.getenv("CONTEXTBRIDGE_TEST_SCORPIO_URL", "http://127.0.0.1:19090")


@pytest.mark.skipif(not LIVE_ENABLED, reason="CONTEXTBRIDGE_RUN_LIVE_INTEGRATION != 1")
@pytest.mark.asyncio
async def test_live_quantumleap_temporal_queries_and_aggregation() -> None:
    suffix = uuid.uuid4().hex[:8]
    tenant = f"ql_{suffix}"
    entity_id = f"urn:ngsi-ld:TemperatureSensor:ql-{suffix}"
    inst_id = f"inst-ql-{suffix}"

    async with httpx.AsyncClient(timeout=10.0) as client:
        ver = await client.get(f"{QL_URL}/version")
        if ver.status_code != 200:
            pytest.skip(f"QuantumLeap unavailable at {QL_URL}")

        headers = {"Fiware-Service": tenant, "Fiware-ServicePath": "/"}
        notify_resp = await client.post(
            f"{QL_URL}/v2/notify",
            headers=headers,
            json={
                "subscriptionId": f"sub-{suffix}",
                "data": [
                    {
                        "id": entity_id,
                        "type": "TemperatureSensor",
                        "temperature": {"type": "Number", "value": 20.0},
                        "TimeInstant": {
                            "type": "DateTime",
                            "value": "2026-12-01T10:00:00.000Z",
                        },
                    }
                ],
            },
        )
        assert notify_resp.status_code in (200, 204), notify_resp.text

        notify_resp2 = await client.post(
            f"{QL_URL}/v2/notify",
            headers=headers,
            json={
                "subscriptionId": f"sub-{suffix}",
                "data": [
                    {
                        "id": entity_id,
                        "type": "TemperatureSensor",
                        "temperature": {"type": "Number", "value": 26.0},
                        "TimeInstant": {
                            "type": "DateTime",
                            "value": "2026-12-01T10:30:00.000Z",
                        },
                    }
                ],
            },
        )
        assert notify_resp2.status_code in (200, 204), notify_resp2.text

        # Briefly wait if Timescale hypertable initialization takes a moment
        await asyncio.sleep(0.5)

    engine = create_async_engine(DB_URL, pool_pre_ping=True)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    repo = PostgresRepository(sf)
    service = ContextBridgeService(
        repository=repo,
        secret_store=EnvSecretStoreAdapter(),
        sdm_port=OfflineSmartDataModelsAdapter(),
        audit=StructlogAuditAdapter(),
        adapters={
            BrokerVendor.ORION_V2: OrionV2Adapter(allow_http_local=True),
            BrokerVendor.SCORPIO: ScorpioAdapter(allow_http_local=True),
            BrokerVendor.ORION_LD: OrionLdAdapter(allow_http_local=True),
        },
    )

    try:
        await repo.ensure_installation(
            Installation(installation_id=inst_id, display_name="Live QuantumLeap Test")
        )
        broker_id = f"orion-ql-{suffix}"
        await repo.upsert_broker(
            BrokerProfile(
                broker_id=broker_id,
                installation_id=inst_id,
                display_name="Orion v2 + QuantumLeap",
                vendor=BrokerVendor.ORION_V2,
                base_url=ORION_V2_URL,
                allowed_tenants=(tenant,),
                allowed_context_urls=(),
                allow_temporal=True,
                temporal_base_url=QL_URL,
                capabilities=BrokerCapabilities(
                    spec_level="NGSI-v2",
                    temporal_api=CapabilitySupport.SUPPORTED,
                ),
            )
        )
        principal = Principal(
            subject="temporal-analyst",
            issuer="local",
            client_id="cli",
            installation_id=inst_id,
            scopes=frozenset({SCOPE_NGSI_READ}),
            allowed_tenants=(tenant,),
        )

        # Planner validates QuantumLeap routing
        plan = await service.plan_unified_query(
            principal=principal,
            operation="temporal",
            time_at="2026-12-01T09:00:00Z",
            aggr_methods=(AggregationMethod.AVG,),
            aggr_period_duration="PT1H",
            tenant=tenant,
        )
        assert plan["steps"][0]["target_kind"] == "temporal_quantumleap"

        # Live raw temporal query via QuantumLeap
        raw_page = await service.query_temporal_entities(
            principal=principal,
            query=TemporalEntityQuery(
                broker_id=broker_id,
                entity_id=entity_id,
                timerel=TemporalRelation.BETWEEN,
                time_at="2026-12-01T09:00:00Z",
                end_time_at="2026-12-01T12:00:00Z",
                tenant=tenant,
            ),
        )
        assert raw_page.returned_count == 1

        # Live aggregated AVG query via QuantumLeap TimescaleDB backend
        aggr_page = await service.query_temporal_entities(
            principal=principal,
            query=TemporalEntityQuery(
                broker_id=broker_id,
                entity_id=entity_id,
                attrs=("temperature",),
                timerel=TemporalRelation.BETWEEN,
                time_at="2026-12-01T09:00:00Z",
                end_time_at="2026-12-01T12:00:00Z",
                aggr_methods=(AggregationMethod.AVG,),
                aggr_period_duration="PT1H",
                tenant=tenant,
            ),
        )
        assert aggr_page.returned_count == 1
    finally:
        await engine.dispose()
