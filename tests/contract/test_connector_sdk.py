"""Contract tests for the typed Connector SDK (P5-001)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import httpx
import pytest

from contextbridge.adapters.outbound.iot_agent import NodeLibIoTAgentAdapter
from contextbridge.domain import (
    BrokerCapabilities,
    BrokerProfile,
    BrokerVendor,
    IoTAgentProfile,
    IoTAgentProtocol,
)
from contextbridge.ports import BrokerCredentials
from contextbridge.sdk import (
    ConnectorDescriptor,
    ConnectorKind,
    verify_broker_connector_contract,
    verify_iot_agent_connector_contract,
)


def _load_example_connector_cls() -> type:
    example_path = Path(__file__).resolve().parents[2] / "examples" / "custom_connector_example.py"
    spec = importlib.util.spec_from_file_location("custom_connector_example", example_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.StaticExampleBrokerConnector  # type: ignore[no-any-return]


@pytest.mark.asyncio
async def test_connector_sdk_verifies_example_broker_and_iot_agent_contracts() -> None:
    fixtures = [
        {"id": "urn:ngsi-ld:Pump:demo-1", "type": "Pump", "rpm": 1200},
        {"id": "urn:ngsi-ld:Pump:demo-2", "type": "Pump", "rpm": 1450},
    ]
    cls = _load_example_connector_cls()
    connector = cls(fixtures)
    assert isinstance(connector.descriptor, ConnectorDescriptor)
    assert connector.descriptor.kind == ConnectorKind.CONTEXT_BROKER

    profile = BrokerProfile(
        broker_id="example-static-1",
        installation_id="inst-sdk",
        display_name="Static SDK Broker",
        vendor=BrokerVendor.ORION_LD,
        base_url="https://example.sensifai.eu",
        allowed_tenants=(),
        allowed_context_urls=(),
        capabilities=BrokerCapabilities(spec_level="NGSI-LD"),
    )
    report = await verify_broker_connector_contract(
        connector,
        profile,
        BrokerCredentials(headers={}),
        sample_entity_id="urn:ngsi-ld:Pump:demo-1",
    )
    assert report["contract"] == "BrokerPort"
    assert report["types_count"] == 1
    assert report["query_returned_count"] == 2
    assert report["fetched_sample_entity"] is True

    def iot_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/iot/about":
            return httpx.Response(200, json={"libVersion": "4.14.0"})
        if request.url.path == "/iot/services":
            return httpx.Response(200, json={"services": [{"apikey": "must-be-redacted"}]})
        if request.url.path == "/iot/devices":
            return httpx.Response(200, json={"devices": []})
        return httpx.Response(404)

    iot_adapter = NodeLibIoTAgentAdapter(
        allow_http_local=True, transport=httpx.MockTransport(iot_handler)
    )
    iot_report = await verify_iot_agent_connector_contract(
        iot_adapter,
        IoTAgentProfile(
            agent_id="iota-sdk",
            installation_id="inst-sdk",
            display_name="SDK IoT",
            protocol=IoTAgentProtocol.JSON,
            base_url="http://127.0.0.1:4041",
        ),
        BrokerCredentials(headers={}),
    )
    assert iot_report["contract"] == "IoTAgentPort"
    assert iot_report["services_count"] == 1
