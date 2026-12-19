"""Live broker relationship graph, asset hierarchy & provenance tests on Scorpio & Postgres."""

from __future__ import annotations

import os
import uuid

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from contextbridge.adapters.outbound.ngsi_ld import ScorpioAdapter
from contextbridge.adapters.outbound.postgres import PostgresRepository
from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter
from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
from contextbridge.application import ContextBridgeService
from contextbridge.domain import (
    SCOPE_NGSI_READ,
    BrokerCapabilities,
    BrokerProfile,
    BrokerVendor,
    DeviceEntityMapping,
    Installation,
    Principal,
)
from contextbridge.infrastructure.logging import StructlogAuditAdapter

LIVE_ENABLED = os.getenv("CONTEXTBRIDGE_RUN_LIVE_INTEGRATION", "0") == "1"
DB_URL = os.getenv(
    "CONTEXTBRIDGE_TEST_DATABASE_URL",
    "postgresql+asyncpg://contextbridge:contextbridge_dev_pw@127.0.0.1:15432/contextbridge",
)
SCORPIO_URL = os.getenv("CONTEXTBRIDGE_TEST_SCORPIO_URL", "http://127.0.0.1:19090")


@pytest.mark.skipif(not LIVE_ENABLED, reason="CONTEXTBRIDGE_RUN_LIVE_INTEGRATION != 1")
@pytest.mark.asyncio
async def test_live_scorpio_graph_traversal_reverse_lookup_and_provenance() -> None:
    suffix = uuid.uuid4().hex[:8]
    site_id = f"urn:ngsi-ld:Site:plant-{suffix}"
    machine_id = f"urn:ngsi-ld:Machine:pump-{suffix}"
    inst_id = f"inst-graph-{suffix}"
    broker_id = f"scorpio-graph-{suffix}"

    async with httpx.AsyncClient(timeout=10.0) as client:
        probe = await client.get(f"{SCORPIO_URL}/ngsi-ld/v1/types")
        if probe.status_code >= 500:
            pytest.skip("Scorpio unavailable")

        r1 = await client.post(
            f"{SCORPIO_URL}/ngsi-ld/v1/entities",
            json={
                "id": site_id,
                "type": "Site",
                "name": {"type": "Property", "value": f"Plant {suffix}"},
            },
        )
        assert r1.status_code in (200, 201), r1.text

        r2 = await client.post(
            f"{SCORPIO_URL}/ngsi-ld/v1/entities",
            json={
                "id": machine_id,
                "type": "Machine",
                "isPartOf": {"type": "Relationship", "object": site_id},
                "temperature": {
                    "type": "Property",
                    "value": 63.4,
                    "observedAt": "2026-12-02T11:00:00Z",
                },
            },
        )
        assert r2.status_code in (200, 201), r2.text

    engine = create_async_engine(DB_URL, pool_pre_ping=True)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    repo = PostgresRepository(sf)
    service = ContextBridgeService(
        repository=repo,
        secret_store=EnvSecretStoreAdapter(),
        sdm_port=OfflineSmartDataModelsAdapter(),
        audit=StructlogAuditAdapter(),
        adapters={BrokerVendor.SCORPIO: ScorpioAdapter(allow_http_local=True)},
    )

    try:
        await repo.ensure_installation(
            Installation(installation_id=inst_id, display_name="Live Graph Test")
        )
        await repo.upsert_broker(
            BrokerProfile(
                broker_id=broker_id,
                installation_id=inst_id,
                display_name="Scorpio Live",
                vendor=BrokerVendor.SCORPIO,
                base_url=SCORPIO_URL,
                allowed_tenants=(),
                allowed_context_urls=(),
                capabilities=BrokerCapabilities(spec_level="NGSI-LD"),
            )
        )
        principal = Principal(
            subject="twin-engineer",
            issuer="local",
            client_id="cli",
            installation_id=inst_id,
            scopes=frozenset({SCOPE_NGSI_READ}),
            roles=frozenset({"admin"}),
        )
        await service.upsert_device_mapping(
            principal=principal,
            mapping=DeviceEntityMapping(
                installation_id=inst_id,
                agent_id="iota-json-live",
                device_id=f"dev-pump-{suffix}",
                broker_id=broker_id,
                entity_id=machine_id,
                entity_type="Machine",
                asset_id=site_id,
                parent_entity_id=machine_id,
            ),
        )

        # Traverse downward from Site via reverse isPartOf lookup + Postgres mapping
        hier = await service.get_asset_hierarchy(
            principal=principal,
            broker_id=broker_id,
            root_entity_id=site_id,
            max_depth=2,
        )
        assert {n["id"] for n in hier["nodes"]} == {site_id, machine_id}
        assert hier["tiers_present"] == ["site", "machine"]
        assert hier["mapped_devices"][0]["device_id"] == f"dev-pump-{suffix}"

        # Provenance extraction on machine (observedAt present) vs site (observedAt None)
        p_machine = await service.normalize_entity_provenance(
            principal=principal, broker_id=broker_id, entity_id=machine_id
        )
        assert p_machine["provenance"]["observed_at"] == "2026-12-02T11:00:00Z"
        assert p_machine["provenance"]["linked_device_ids"] == [f"dev-pump-{suffix}"]

        p_site = await service.normalize_entity_provenance(
            principal=principal, broker_id=broker_id, entity_id=site_id
        )
        assert p_site["provenance"]["observed_at"] is None
    finally:
        async with httpx.AsyncClient(timeout=10.0) as cleanup:
            await cleanup.delete(f"{SCORPIO_URL}/ngsi-ld/v1/entities/{machine_id}")
            await cleanup.delete(f"{SCORPIO_URL}/ngsi-ld/v1/entities/{site_id}")
        await engine.dispose()
