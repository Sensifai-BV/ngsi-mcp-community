"""Contract tests for P1-002 IoTAgentPort, Schema 0006, and NodeLibIoTAgentAdapter."""

from __future__ import annotations

import httpx
import pytest

from contextbridge.adapters.outbound.iot_agent import NodeLibIoTAgentAdapter
from contextbridge.adapters.outbound.postgres import InMemoryRepository
from contextbridge.domain import (
    CapabilitySupport,
    DeviceEntityMapping,
    DomainError,
    ErrorCode,
    IoTAgentProfile,
    IoTAgentProtocol,
)
from contextbridge.ports import BrokerCredentials


def _profile() -> IoTAgentProfile:
    return IoTAgentProfile(
        agent_id="iota-json-1",
        installation_id="inst-1",
        display_name="Factory JSON IoT Agent",
        protocol=IoTAgentProtocol.JSON,
        base_url="http://127.0.0.1:4041",
        broker_id="orion-v2-1",
        allowed_tenants=("factory",),
    )


@pytest.mark.asyncio
async def test_nodelib_probe_services_devices_and_redacts_secrets() -> None:
    seen_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(dict(request.headers))
        if request.url.path == "/iot/about":
            return httpx.Response(
                200,
                json={"libVersion": "3.14.0", "port": "4041", "baseRoot": "/"},
            )
        if request.url.path == "/iot/services":
            return httpx.Response(
                200,
                json={
                    "count": 1,
                    "services": [
                        {
                            "_id": "svc-1",
                            "apikey": "super-secret-apikey-123",
                            "token": "Bearer hidden",
                            "cbroker": "http://orion:1026",
                            "entity_type": "TemperatureSensor",
                            "resource": "/iot/json",
                        }
                    ],
                },
            )
        if request.url.path == "/iot/devices":
            return httpx.Response(
                200,
                json={
                    "count": 1,
                    "devices": [
                        {
                            "device_id": "sensor-temp-01",
                            "entity_name": "urn:ngsi-ld:TemperatureSensor:01",
                            "entity_type": "TemperatureSensor",
                            "protocol": "IoTA-JSON",
                            "transport": "HTTP",
                            "apikey": "device-secret",
                            "attributes": [
                                {"object_id": "t", "name": "temperature", "type": "Number"}
                            ],
                            "commands": [{"name": "calibrate", "type": "command"}],
                            "static_attributes": [
                                {"name": "category", "type": "Text", "value": "hvac"}
                            ],
                        }
                    ],
                },
            )
        if request.url.path == "/iot/devices/sensor-temp-01":
            return httpx.Response(
                200,
                json={
                    "device_id": "sensor-temp-01",
                    "entity_name": "urn:ngsi-ld:TemperatureSensor:01",
                    "entity_type": "TemperatureSensor",
                    "protocol": "IoTA-JSON",
                    "transport": "HTTP",
                    "attributes": [{"object_id": "t", "name": "temperature", "type": "Number"}],
                },
            )
        return httpx.Response(404, json={"name": "DEVICE_NOT_FOUND", "message": "not found"})

    adapter = NodeLibIoTAgentAdapter(
        allow_http_local=True,
        transport=httpx.MockTransport(handler),
    )
    profile = _profile()
    creds = BrokerCredentials(headers={})

    caps, version, about = await adapter.probe_agent(profile, creds)
    assert version == "3.14.0"
    assert about["port"] == "4041"
    assert caps.about_endpoint == CapabilitySupport.SUPPORTED
    assert caps.services_api == CapabilitySupport.SUPPORTED
    assert caps.devices_api == CapabilitySupport.SUPPORTED
    assert caps.commands_support == CapabilitySupport.SUPPORTED

    services = await adapter.list_services(profile, creds, tenant="factory")
    assert len(services) == 1
    assert services[0]["apikey"] == "[REDACTED]"
    assert services[0]["token"] == "[REDACTED]"
    assert services[0]["entity_type"] == "TemperatureSensor"

    devices = await adapter.list_devices(profile, creds, tenant="factory")
    assert len(devices) == 1
    assert devices[0].device_id == "sensor-temp-01"
    assert devices[0].commands == ({"name": "calibrate", "type": "command"},)

    dev = await adapter.get_device(profile, creds, device_id="sensor-temp-01", tenant="factory")
    assert dev.entity_name == "urn:ngsi-ld:TemperatureSensor:01"
    assert any(h.get("fiware-service") == "factory" for h in seen_headers)

    with pytest.raises(DomainError) as exc_info:
        await adapter.get_device(profile, creds, device_id="missing", tenant="factory")
    assert exc_info.value.code == ErrorCode.NOT_FOUND


@pytest.mark.asyncio
async def test_nodelib_blocks_private_url_when_disallowed() -> None:
    adapter = NodeLibIoTAgentAdapter(allow_http_local=False)
    with pytest.raises(DomainError) as exc_info:
        await adapter.probe_agent(_profile(), BrokerCredentials(headers={}))
    assert exc_info.value.code == ErrorCode.SSRF_BLOCKED


@pytest.mark.asyncio
async def test_inmemory_repository_iot_agent_and_mappings_crud() -> None:
    repo = InMemoryRepository()
    profile = await repo.upsert_iot_agent(_profile())
    assert profile.agent_id == "iota-json-1"
    assert (await repo.get_iot_agent("inst-1", "iota-json-1")) is not None
    assert len(await repo.list_iot_agents("inst-1")) == 1
    assert len(await repo.list_iot_agents("other-inst")) == 0

    mapping = await repo.upsert_device_mapping(
        DeviceEntityMapping(
            installation_id="inst-1",
            agent_id="iota-json-1",
            device_id="sensor-temp-01",
            broker_id="orion-v2-1",
            entity_id="urn:ngsi-ld:TemperatureSensor:01",
            entity_type="TemperatureSensor",
            asset_id="urn:ngsi-ld:Machine:pump-7",
            parent_entity_id="urn:ngsi-ld:Building:plant-a",
            location="hall-2",
        )
    )
    assert mapping.asset_id == "urn:ngsi-ld:Machine:pump-7"
    by_asset = await repo.list_device_mappings("inst-1", asset_id="urn:ngsi-ld:Machine:pump-7")
    assert len(by_asset) == 1
    assert by_asset[0].device_id == "sensor-temp-01"


@pytest.mark.asyncio
async def test_mcp_server_exposes_all_catalog_tools_and_invokes_iot_agent() -> None:
    import json

    from contextbridge.adapters.inbound.mcp.server import create_mcp_server
    from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter
    from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
    from contextbridge.application import ContextBridgeService
    from contextbridge.domain import TOOL_POLICY_CATALOG
    from contextbridge.infrastructure.logging import StructlogAuditAdapter

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/iot/about":
            return httpx.Response(200, json={"libVersion": "4.14.0", "version": "3.14.0"})
        if request.url.path == "/iot/services":
            return httpx.Response(
                200,
                json={"count": 1, "services": [{"apikey": "hidden", "entity_type": "Pump"}]},
            )
        if request.url.path == "/iot/devices":
            return httpx.Response(
                200,
                json={
                    "count": 1,
                    "devices": [
                        {
                            "device_id": "d-1",
                            "entity_name": "urn:ngsi-ld:Pump:1",
                            "entity_type": "Pump",
                            "attributes": [{"object_id": "t", "name": "temperature"}],
                        }
                    ],
                },
            )
        if request.url.path == "/iot/devices/d-1":
            return httpx.Response(
                200,
                json={
                    "device_id": "d-1",
                    "entity_name": "urn:ngsi-ld:Pump:1",
                    "entity_type": "Pump",
                    "attributes": [{"object_id": "t", "name": "temperature"}],
                },
            )
        return httpx.Response(404, json={})

    repo = InMemoryRepository()
    await repo.upsert_iot_agent(_profile())
    service = ContextBridgeService(
        repository=repo,
        secret_store=EnvSecretStoreAdapter(),
        sdm_port=OfflineSmartDataModelsAdapter(),
        audit=StructlogAuditAdapter(),
        adapters={},
        iot_agent_adapter=NodeLibIoTAgentAdapter(
            allow_http_local=True,
            transport=httpx.MockTransport(handler),
        ),
    )
    mcp = create_mcp_server(
        service=service,
        sdm_port=OfflineSmartDataModelsAdapter(),
        default_installation_id="inst-1",
        allow_stdio_local=True,
    )
    tools = await mcp.list_tools()
    tool_names = {t.name for t in tools}
    for spec in TOOL_POLICY_CATALOG:
        assert spec.name in tool_names

    raw_health = await mcp.call_tool("get_iot_agent_health", {"agent_id": "iota-json-1"})
    health_data = json.loads(raw_health.content[0].text)
    assert health_data["probe_ok"] is True
    assert health_data["version"] == "4.14.0"

    raw_diag = await mcp.call_tool(
        "diagnose_device",
        {"agent_id": "iota-json-1", "device_id": "d-1", "tenant": "factory"},
    )
    diag = json.loads(raw_diag.content[0].text)
    assert diag["observed"]["evidence_tier"] == "observed"
    assert diag["inferred"][0]["code"] == "linked_broker_unreachable"
