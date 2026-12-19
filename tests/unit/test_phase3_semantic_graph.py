"""Phase 3 tests: Graph Extraction, Cycle Detection, Hierarchy, SDM, Semantic Query & Provenance."""

from __future__ import annotations

import json

import httpx
import pytest

from contextbridge.adapters.inbound.mcp.server import create_mcp_server
from contextbridge.adapters.outbound.ngsi_ld import OrionLdAdapter
from contextbridge.adapters.outbound.postgres import InMemoryRepository
from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter
from contextbridge.adapters.outbound.smart_data_models import (
    ETSI_CORE_CONTEXT_V19,
    OfflineSmartDataModelsAdapter,
)
from contextbridge.application import ContextBridgeService
from contextbridge.domain import (
    BrokerCapabilities,
    BrokerProfile,
    BrokerVendor,
    DeviceEntityMapping,
    DomainError,
    ErrorCode,
    FilterOperator,
    Installation,
    SemanticFilterClause,
    build_semantic_query_assistance,
    classify_hierarchy_tier,
    extract_entity_provenance,
    extract_entity_relationships,
)
from contextbridge.infrastructure.logging import StructlogAuditAdapter


def test_relationship_extraction_handles_single_multiattr_list_and_v2_refs() -> None:
    entity = {
        "id": "urn:ngsi-ld:Line:A",
        "type": "ProductionLine",
        "locatedIn": {"type": "Relationship", "object": "urn:ngsi-ld:Building:1"},
        "hasDevice": [
            {
                "type": "Relationship",
                "object": "urn:ngsi-ld:Device:d1",
                "datasetId": "urn:ds:1",
                "observedAt": "2026-12-01T10:00:00Z",
            },
            {
                "type": "Relationship",
                "object": "urn:ngsi-ld:Device:d2",
                "datasetId": "urn:ds:2",
            },
        ],
        "refMachine": "urn:ngsi-ld:Machine:m1",
    }
    edges = extract_entity_relationships(entity)
    assert len(edges) == 4
    assert {e.target_id for e in edges} == {
        "urn:ngsi-ld:Building:1",
        "urn:ngsi-ld:Device:d1",
        "urn:ngsi-ld:Device:d2",
        "urn:ngsi-ld:Machine:m1",
    }
    assert classify_hierarchy_tier("ProductionLine") == ("line", 4)
    assert classify_hierarchy_tier("Machine") == ("machine", 5)


def test_provenance_never_fabricates_timestamps_and_semantic_assistant_blocks_injection() -> None:
    prov = extract_entity_provenance(
        {"id": "urn:ngsi-ld:Asset:1", "type": "Asset", "status": "ok"},
        broker_id="b-1",
        vendor="orion-ld",
        tenant="eu",
        retrieved_at="2026-12-02T11:00:00Z",
    )
    assert prov.observed_at is None
    assert prov.modified_at is None

    assist = build_semantic_query_assistance(
        clauses=(
            SemanticFilterClause("temperature", FilterOperator.GTE, 20.5),
            SemanticFilterClause("customTag", FilterOperator.EQ, "lineA"),
        ),
        vendor=BrokerVendor.ORION_LD,
        schema_properties=("temperature", "relativeHumidity"),
    )
    assert assist.q_expression == 'temperature>=20.5;customTag=="lineA"'
    assert assist.known_attributes == ("temperature",)
    assert assist.unknown_attributes == ("customTag",)
    assert len(assist.warnings) == 1

    with pytest.raises(DomainError) as exc_unsafe:
        build_semantic_query_assistance(
            clauses=(SemanticFilterClause("bad;drop", FilterOperator.EQ, 1),)
        )
    assert exc_unsafe.value.code == ErrorCode.VALIDATION_FAILED


@pytest.mark.asyncio
async def test_phase3_graph_cycle_detection_hierarchy_and_sdm_mcp_tools() -> None:
    entities = {
        "urn:ngsi-ld:Site:plant-1": {
            "id": "urn:ngsi-ld:Site:plant-1",
            "type": "Site",
            "name": {"type": "Property", "value": "Ghent Plant"},
            "hasSubSystem": {"type": "Relationship", "object": "urn:ngsi-ld:Machine:m-1"},
        },
        "urn:ngsi-ld:Machine:m-1": {
            "id": "urn:ngsi-ld:Machine:m-1",
            "type": "Machine",
            "isPartOf": {"type": "Relationship", "object": "urn:ngsi-ld:Site:plant-1"},
            "temperature": {
                "type": "Property",
                "value": 55.2,
                "observedAt": "2026-12-02T10:50:00Z",
            },
        },
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/ngsi-ld/v1/entities/"):
            eid = request.url.path.rsplit("/", 1)[-1]
            if eid in entities:
                return httpx.Response(200, json=entities[eid])
            return httpx.Response(404, json={"title": "Not Found"})
        if request.url.path == "/ngsi-ld/v1/entities":
            return httpx.Response(200, headers={"NGSILD-Results-Count": "0"}, json=[])
        return httpx.Response(404, json={})

    repo = InMemoryRepository()
    repo.installations["inst-1"] = Installation(
        installation_id="inst-1", display_name="Phase 3 Inst"
    )
    await repo.upsert_broker(
        BrokerProfile(
            broker_id="b-ld",
            installation_id="inst-1",
            display_name="LD",
            vendor=BrokerVendor.ORION_LD,
            base_url="https://ld.example.eu",
            allowed_tenants=(),
            allowed_context_urls=(),
            capabilities=BrokerCapabilities(spec_level="NGSI-LD"),
        )
    )
    await repo.upsert_device_mapping(
        DeviceEntityMapping(
            installation_id="inst-1",
            agent_id="iota-1",
            device_id="pump-temp-01",
            broker_id="b-ld",
            entity_id="urn:ngsi-ld:Sensor:t1",
            entity_type="TemperatureSensor",
            asset_id="urn:ngsi-ld:Site:plant-1",
            parent_entity_id="urn:ngsi-ld:Machine:m-1",
        )
    )
    service = ContextBridgeService(
        repository=repo,
        secret_store=EnvSecretStoreAdapter(),
        sdm_port=OfflineSmartDataModelsAdapter(),
        audit=StructlogAuditAdapter(),
        adapters={BrokerVendor.ORION_LD: OrionLdAdapter(transport=httpx.MockTransport(handler))},
    )
    mcp = create_mcp_server(
        service=service,
        sdm_port=OfflineSmartDataModelsAdapter(),
        default_installation_id="inst-1",
        allow_stdio_local=True,
    )

    graph_raw = await mcp.call_tool(
        "traverse_relationship_graph",
        {"broker_id": "b-ld", "root_entity_id": "urn:ngsi-ld:Site:plant-1", "max_depth": 3},
    )
    graph = json.loads(graph_raw.content[0].text)
    assert graph["node_count"] == 2
    assert any(e["cycle_detected"] is True for e in graph["edges"])

    hier_raw = await mcp.call_tool(
        "get_asset_hierarchy",
        {"broker_id": "b-ld", "root_entity_id": "urn:ngsi-ld:Site:plant-1"},
    )
    hier = json.loads(hier_raw.content[0].text)
    assert hier["tiers_present"] == ["site", "machine"]
    assert hier["mapped_devices"][0]["device_id"] == "pump-temp-01"

    sdm_raw = await mcp.call_tool(
        "validate_sdm_entity",
        {
            "entity": {
                "@context": ETSI_CORE_CONTEXT_V19,
                "id": "urn:ngsi-ld:Machine:1",
                "type": "Machine",
                "temperature": 45.0,
            }
        },
    )
    sdm_rep = json.loads(sdm_raw.content[0].text)
    assert sdm_rep["valid"] is True
    assert sdm_rep["known_properties"] == ["temperature"]

    assist_raw = await mcp.call_tool(
        "assist_semantic_query",
        {
            "clauses": [{"attribute": "temperature", "operator": "gt", "value": 30}],
            "model_name": "Machine",
        },
    )
    assist_res = json.loads(assist_raw.content[0].text)
    assert assist_res["q"] == "temperature>30"
