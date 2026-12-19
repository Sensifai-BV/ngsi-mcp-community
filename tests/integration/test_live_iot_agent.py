"""Live PostgreSQL + IoTAgent-JSON + Orion-v2 integration tests (P1-002..P1-006)."""

from __future__ import annotations

import os
import uuid
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from contextbridge.adapters.outbound.iot_agent import NodeLibIoTAgentAdapter
from contextbridge.adapters.outbound.ngsi_ld import OrionV2Adapter
from contextbridge.adapters.outbound.postgres import PostgresRepository
from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter
from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
from contextbridge.application import ContextBridgeService
from contextbridge.domain import (
    SCOPE_NGSI_READ,
    BrokerProfile,
    BrokerVendor,
    CapabilitySupport,
    DeviceEntityMapping,
    DomainError,
    ErrorCode,
    Installation,
    IoTAgentProfile,
    IoTAgentProtocol,
    Principal,
)
from contextbridge.infrastructure.logging import StructlogAuditAdapter

LIVE_ENABLED = os.getenv("CONTEXTBRIDGE_RUN_LIVE_INTEGRATION", "0") == "1"
DB_URL = os.getenv(
    "CONTEXTBRIDGE_TEST_DATABASE_URL",
    "postgresql+asyncpg://contextbridge:contextbridge_dev_pw@127.0.0.1:15432/contextbridge",
)
IOTA_NORTH_URL = os.getenv("CONTEXTBRIDGE_TEST_IOTA_URL", "http://127.0.0.1:14041")
IOTA_SOUTH_URL = os.getenv("CONTEXTBRIDGE_TEST_IOTA_SOUTH_URL", "http://127.0.0.1:17896")
ORION_V2_URL = os.getenv("CONTEXTBRIDGE_TEST_ORION_V2_URL", "http://127.0.0.1:11027")


@pytest.mark.skipif(not LIVE_ENABLED, reason="CONTEXTBRIDGE_RUN_LIVE_INTEGRATION != 1")
@pytest.mark.asyncio
async def test_live_iot_agent_discovery_devices_mapping_and_diagnostics() -> None:
    suffix = uuid.uuid4().hex[:8]
    tenant = f"iot_{suffix}"
    apikey = f"secret_apikey_{suffix}"
    entity_temp = f"PumpTemp:{suffix}"
    entity_vib = f"PumpVib:{suffix}"
    dev_temp = f"dev-temp-{suffix}"
    dev_vib = f"dev-vib-{suffix}"
    asset_id = f"asset:pump-line-{suffix}"
    inst_id = f"inst-iot-{suffix}"
    other_inst_id = f"inst-other-{suffix}"

    async with httpx.AsyncClient(timeout=10.0) as setup_client:
        about_probe = await setup_client.get(f"{IOTA_NORTH_URL}/iot/about")
        if about_probe.status_code != 200:
            pytest.skip(f"IoTAgent-JSON unavailable at {IOTA_NORTH_URL}")

        svc_headers = {"Fiware-Service": tenant, "Fiware-ServicePath": "/"}
        svc_resp = await setup_client.post(
            f"{IOTA_NORTH_URL}/iot/services",
            headers=svc_headers,
            json={
                "services": [
                    {
                        "apikey": apikey,
                        "cbroker": "http://orion-v2:1026",
                        "entity_type": "SensorReading",
                        "resource": "/iot/json",
                    }
                ]
            },
        )
        assert svc_resp.status_code in (200, 201), svc_resp.text

        dev_resp = await setup_client.post(
            f"{IOTA_NORTH_URL}/iot/devices",
            headers=svc_headers,
            json={
                "devices": [
                    {
                        "device_id": dev_temp,
                        "entity_name": entity_temp,
                        "entity_type": "SensorReading",
                        "apikey": apikey,
                        "transport": "HTTP",
                        "protocol": "IoTA-JSON",
                        "attributes": [{"object_id": "t", "name": "temperature", "type": "Number"}],
                    },
                    {
                        "device_id": dev_vib,
                        "entity_name": entity_vib,
                        "entity_type": "SensorReading",
                        "apikey": apikey,
                        "transport": "HTTP",
                        "protocol": "IoTA-JSON",
                        "attributes": [{"object_id": "v", "name": "vibration", "type": "Number"}],
                    },
                ]
            },
        )
        assert dev_resp.status_code in (200, 201), dev_resp.text

        # Send live telemetry ONLY for dev_temp so dev_vib tests entity_not_materialized!
        south_resp = await setup_client.post(
            f"{IOTA_SOUTH_URL}/iot/json",
            params={"k": apikey, "i": dev_temp},
            json={"t": 42.5},
        )
        assert south_resp.status_code in (200, 204), south_resp.text

    engine = create_async_engine(DB_URL, pool_pre_ping=True)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    repo = PostgresRepository(sf)
    service = ContextBridgeService(
        repository=repo,
        secret_store=EnvSecretStoreAdapter(),
        sdm_port=OfflineSmartDataModelsAdapter(),
        audit=StructlogAuditAdapter(),
        adapters={BrokerVendor.ORION_V2: OrionV2Adapter(allow_http_local=True)},
        iot_agent_adapter=NodeLibIoTAgentAdapter(allow_http_local=True),
    )

    try:
        await repo.ensure_installation(
            Installation(installation_id=inst_id, display_name="Live IoT Test")
        )
        await repo.ensure_installation(
            Installation(installation_id=other_inst_id, display_name="Other Tenant")
        )
        broker_id = f"orionv2-{suffix}"
        agent_id = f"iota-json-{suffix}"
        await repo.upsert_broker(
            BrokerProfile(
                broker_id=broker_id,
                installation_id=inst_id,
                display_name="Live Orion v2",
                vendor=BrokerVendor.ORION_V2,
                base_url=ORION_V2_URL,
                allowed_tenants=(tenant,),
                allowed_context_urls=(),
                enabled=True,
            )
        )
        await repo.upsert_iot_agent(
            IoTAgentProfile(
                agent_id=agent_id,
                installation_id=inst_id,
                display_name="Live IoTAgent-JSON",
                protocol=IoTAgentProtocol.JSON,
                base_url=IOTA_NORTH_URL,
                broker_id=broker_id,
                allowed_tenants=(tenant,),
                enabled=True,
            )
        )

        principal = Principal(
            subject="iot-operator",
            issuer="https://logto.local",
            client_id="mcp-cli",
            installation_id=inst_id,
            scopes=frozenset({SCOPE_NGSI_READ}),
            allowed_tenants=(tenant,),
            roles=frozenset({"operator"}),
        )

        # P1-003: Discovery & live probe
        agents = await service.list_iot_agents(principal=principal)
        assert [a.agent_id for a in agents] == [agent_id]

        probed, about = await service.probe_iot_agent(principal=principal, agent_id=agent_id)
        assert probed.last_probe_ok is True
        assert probed.version is not None
        assert probed.capabilities.about_endpoint == CapabilitySupport.SUPPORTED
        assert probed.capabilities.services_api == CapabilitySupport.SUPPORTED
        assert probed.capabilities.devices_api == CapabilitySupport.SUPPORTED
        assert "libVersion" in about or "version" in about

        # P1-004: Device inspection + secret non-leakage
        devices = await service.list_registered_devices(
            principal=principal, agent_id=agent_id, tenant=tenant
        )
        assert {d.device_id for d in devices} == {dev_temp, dev_vib}
        details = await service.get_device_details(
            principal=principal, agent_id=agent_id, device_id=dev_temp, tenant=tenant
        )
        assert details.entity_name == entity_temp
        assert apikey not in str(details)

        # Verify raw service list via adapter NEVER exposes apikey
        adapter = NodeLibIoTAgentAdapter(allow_http_local=True)
        from contextbridge.ports import BrokerCredentials

        services = await adapter.list_services(probed, BrokerCredentials(headers={}), tenant=tenant)
        assert len(services) == 1
        assert services[0]["apikey"] == "[REDACTED]"
        assert apikey not in str(services)

        admin_principal = Principal(
            subject="iot-admin",
            issuer="https://logto.local",
            client_id="mcp-cli",
            installation_id=inst_id,
            scopes=frozenset({SCOPE_NGSI_READ}),
            allowed_tenants=(tenant,),
            roles=frozenset({"admin"}),
        )

        # P1-006: Multi-device-to-asset mapping stored in PostgreSQL & retrieved
        await service.upsert_device_mapping(
            principal=admin_principal,
            mapping=DeviceEntityMapping(
                installation_id=inst_id,
                agent_id=agent_id,
                device_id=dev_temp,
                broker_id=broker_id,
                entity_id=entity_temp,
                entity_type="SensorReading",
                asset_id=asset_id,
                location="bay-3",
            ),
        )
        await service.upsert_device_mapping(
            principal=admin_principal,
            mapping=DeviceEntityMapping(
                installation_id=inst_id,
                agent_id=agent_id,
                device_id=dev_vib,
                broker_id=broker_id,
                entity_id=entity_vib,
                entity_type="SensorReading",
                asset_id=asset_id,
                location="bay-3",
            ),
        )
        asset_mappings = await service.list_device_mappings(principal=principal, asset_id=asset_id)
        assert {m.device_id for m in asset_mappings} == {dev_temp, dev_vib}

        mapping_view: dict[str, Any] = await service.get_device_entity_mapping(
            principal=principal, agent_id=agent_id, device_id=dev_temp, tenant=tenant
        )
        assert mapping_view["broker_entity_found"] is True
        assert mapping_view["broker_entity"]["temperature"] == 42.5
        assert len(mapping_view["explicit_asset_mappings"]) == 1

        attr_view = await service.list_device_attributes(
            principal=principal, agent_id=agent_id, device_id=dev_temp, tenant=tenant
        )
        assert "temperature" in attr_view["broker_observed_attribute_names"]

        # P1-005: Diagnostics separating observed vs inferred
        healthy_diag = await service.diagnose_device(
            principal=principal, agent_id=agent_id, device_id=dev_temp, tenant=tenant
        )
        assert healthy_diag["observed"]["evidence_tier"] == "observed"
        assert healthy_diag["observed"]["broker_entity_found"] is True
        assert healthy_diag["observed"]["missing_in_broker"] == []
        assert healthy_diag["inferred"][0]["code"] == "healthy_ingestion_path"
        assert healthy_diag["inferred"][0]["evidence_tier"] == "inferred"

        unpop_diag = await service.diagnose_device(
            principal=principal, agent_id=agent_id, device_id=dev_vib, tenant=tenant
        )
        assert unpop_diag["observed"]["broker_entity_found"] is False
        assert unpop_diag["inferred"][0]["code"] == "entity_not_materialized"

        # Installation isolation check
        other_principal = Principal(
            subject="attacker",
            issuer="https://logto.local",
            client_id="mcp-cli",
            installation_id=other_inst_id,
            scopes=frozenset({SCOPE_NGSI_READ}),
        )
        with pytest.raises(DomainError) as exc_iso:
            await service.get_iot_agent(principal=other_principal, agent_id=agent_id)
        assert exc_iso.value.code == ErrorCode.NOT_FOUND

    finally:
        async with httpx.AsyncClient(timeout=10.0) as cleanup:
            svc_headers = {"Fiware-Service": tenant, "Fiware-ServicePath": "/"}
            await cleanup.delete(f"{IOTA_NORTH_URL}/iot/devices/{dev_temp}", headers=svc_headers)
            await cleanup.delete(f"{IOTA_NORTH_URL}/iot/devices/{dev_vib}", headers=svc_headers)
            await cleanup.delete(
                f"{IOTA_NORTH_URL}/iot/services",
                params={"resource": "/iot/json", "apikey": apikey},
                headers=svc_headers,
            )
            await cleanup.delete(f"{ORION_V2_URL}/v2/entities/{entity_temp}", headers=svc_headers)
        await engine.dispose()
