"""MCP protocol conformance tests: Streamable HTTP dual-era + 7 read-only tools + SDM."""

from __future__ import annotations

import json
from typing import Any

import httpx
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.server.subscriptions import InMemorySubscriptionBus, ServerEvent

from contextbridge.adapters.inbound.http.api import create_http_router
from contextbridge.adapters.inbound.http.app import create_asgi_app
from contextbridge.adapters.inbound.http.session import InMemoryDashboardSessionManager
from contextbridge.adapters.inbound.http.webhooks import create_webhook_router
from contextbridge.adapters.inbound.mcp.server import create_mcp_server
from contextbridge.adapters.outbound.ngsi_ld import OrionLdAdapter
from contextbridge.adapters.outbound.postgres import InMemoryRepository
from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter
from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
from contextbridge.application import ContextBridgeService
from contextbridge.domain import (
    BrokerAuthMode,
    BrokerCapabilities,
    BrokerProfile,
    BrokerVendor,
    CapabilitySupport,
)
from contextbridge.infrastructure.logging import StructlogAuditAdapter


def _build_demo_app() -> Any:
    def broker_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/ngsi-ld/v1/types":
            return httpx.Response(
                200,
                json={
                    "typeList": [
                        {
                            "typeName": "WeatherObserved",
                            "attributeNames": ["temperature", "location"],
                        }
                    ]
                },
            )
        if request.url.path.startswith("/ngsi-ld/v1/types/"):
            return httpx.Response(
                200,
                json={"id": "WeatherObserved", "typeName": "WeatherObserved", "entityCount": 3},
            )
        if request.url.path == "/ngsi-ld/v1/attributes":
            return httpx.Response(200, json={"attributeList": ["temperature", "location"]})
        if request.url.path == "/ngsi-ld/v1/entities/urn:ngsi-ld:WeatherObserved:1":
            return httpx.Response(
                200,
                json={
                    "id": "urn:ngsi-ld:WeatherObserved:1",
                    "type": "WeatherObserved",
                    "temperature": 14.2,
                },
            )
        if request.url.path == "/ngsi-ld/v1/entities":
            return httpx.Response(
                200,
                headers={"NGSILD-Results-Count": "1"},
                json=[
                    {
                        "id": "urn:ngsi-ld:WeatherObserved:1",
                        "type": "WeatherObserved",
                        "temperature": 14.2,
                    }
                ],
            )
        if request.url.path == "/ngsi-ld/v1/temporal/entities":
            return httpx.Response(
                200,
                headers={"NGSILD-Results-Count": "1"},
                json=[
                    {
                        "id": "urn:ngsi-ld:WeatherObserved:1",
                        "type": "WeatherObserved",
                        "temperature": [
                            {
                                "type": "Property",
                                "value": 14.2,
                                "observedAt": "2026-11-30T09:00:00Z",
                            }
                        ],
                    }
                ],
            )
        if request.url.path == "/ngsi-ld/v1/subscriptions":
            return httpx.Response(
                200,
                headers={"NGSILD-Results-Count": "1"},
                json=[
                    {
                        "id": "urn:ngsi-ld:Subscription:1",
                        "type": "Subscription",
                        "entities": [{"type": "WeatherObserved"}],
                        "notification": {
                            "endpoint": {
                                "uri": "https://webhook.customer.eu/notify",
                                "notifierInfo": [{"key": "X-API-Key", "value": "secret-token"}],
                            }
                        },
                    }
                ],
            )
        if request.url.path == "/ngsi-ld/v1/subscriptions/urn:ngsi-ld:Subscription:1":
            return httpx.Response(
                200,
                json={
                    "id": "urn:ngsi-ld:Subscription:1",
                    "type": "Subscription",
                    "entities": [{"type": "WeatherObserved"}],
                },
            )
        return httpx.Response(404)

    repo = InMemoryRepository()
    repo.brokers[("default", "demo-orion")] = BrokerProfile(
        broker_id="demo-orion",
        installation_id="default",
        display_name="Demo Orion-LD",
        vendor=BrokerVendor.ORION_LD,
        base_url="https://demo-orion.customer.eu",
        allowed_tenants=("berlin",),
        allowed_context_urls=(),
        auth_mode=BrokerAuthMode.NONE,
        capabilities=BrokerCapabilities(
            spec_level="1.8",
            concise_option=CapabilitySupport.SUPPORTED,
            key_values_option=CapabilitySupport.SUPPORTED,
            pick_omit=CapabilitySupport.SUPPORTED,
            geo_queries=CapabilitySupport.SUPPORTED,
            scope_q=CapabilitySupport.SUPPORTED,
            temporal_api=CapabilitySupport.SUPPORTED,
            subscriptions_api=CapabilitySupport.SUPPORTED,
            list_attributes=CapabilitySupport.SUPPORTED,
            count_header=CapabilitySupport.SUPPORTED,
        ),
    )

    sdm = OfflineSmartDataModelsAdapter()
    adapters = {
        BrokerVendor.ORION_LD: OrionLdAdapter(transport=httpx.MockTransport(broker_handler))
    }
    service = ContextBridgeService(
        repository=repo,
        secret_store=EnvSecretStoreAdapter(),
        sdm_port=sdm,
        audit=StructlogAuditAdapter(),
        adapters=adapters,
    )
    mcp_server = create_mcp_server(service=service, sdm_port=sdm, allow_stdio_local=True)
    return create_asgi_app(
        mcp_server=mcp_server,
        http_router=create_http_router(
            service=service,
            repository=repo,
            secret_store=EnvSecretStoreAdapter(),
            adapters=adapters,
            session_manager=InMemoryDashboardSessionManager(session_secret="z" * 40),
            oidc_adapter=None,
            public_app_url="http://127.0.0.1:8000",
            mcp_public_url="http://127.0.0.1:8000/mcp",
            allowed_origins=["http://127.0.0.1:*", "http://localhost:*"],
            default_installation_id="default",
            allow_local_http_brokers=False,
        ),
        webhook_router=create_webhook_router(
            repository=repo,
        ),
        allowed_hosts=["127.0.0.1:*", "localhost:*"],
        allowed_origins=["http://127.0.0.1:*", "http://localhost:*"],
    )


async def test_mcp_tools_annotations_and_resources_conformance() -> None:
    app = _build_demo_app()
    read_only_tools = {
        "list_brokers",
        "get_broker_capabilities",
        "list_entity_types",
        "get_entity_type_info",
        "list_entity_attributes",
        "get_entity",
        "query_entities",
        "query_temporal_entities",
        "list_subscriptions",
        "get_subscription",
        "get_recent_broker_events",
        "list_iot_agents",
        "get_iot_agent",
        "get_iot_agent_health",
        "get_iot_agent_capabilities",
        "list_registered_devices",
        "get_device_details",
        "get_device_registration",
        "get_device_entity_mapping",
        "list_device_attributes",
        "diagnose_device",
        "list_device_mappings",
        "plan_query",
        "get_query_cache_stats",
        "traverse_relationship_graph",
        "get_asset_hierarchy",
        "validate_sdm_entity",
        "assist_semantic_query",
        "normalize_entity_provenance",
        "preview_change_plan",
        "verify_change_outcome",
    }
    write_tools = {
        "upsert_entity",
        "patch_entity",
        "delete_entity",
        "create_subscription",
        "delete_subscription",
    }
    expected_tools = read_only_tools | write_tools

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8000"
        ) as client:
            # Verify legacy 2025-11-25 initialize negotiation works
            legacy_init = await client.post(
                "/mcp",
                headers={
                    "Accept": "application/json, text/event-stream",
                    "MCP-Protocol-Version": "2025-11-25",
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-11-25",
                        "capabilities": {},
                        "clientInfo": {"name": "legacy-test", "version": "1.0"},
                    },
                },
            )
            assert legacy_init.status_code == 200

            async with streamable_http_client("http://127.0.0.1:8000/mcp", http_client=client) as (
                read_stream,
                write_stream,
            ):
                async with ClientSession(read_stream, write_stream) as session:
                    init_res = await session.initialize()
                    assert init_res.server_info.name == "contextbridge-mcp"

                    tools_res = await session.list_tools()
                    tool_names = {t.name for t in tools_res.tools}
                    assert tool_names == expected_tools
                    for t in tools_res.tools:
                        assert t.annotations is not None
                        if t.name in read_only_tools:
                            assert t.annotations.read_only_hint is True
                            assert t.annotations.destructive_hint is False
                        else:
                            assert t.annotations.read_only_hint is False
                            assert t.annotations.destructive_hint is t.name.startswith("delete_")

                    # Exercise all 7 read-only tools end-to-end
                    for tool_name, args in [
                        ("list_brokers", {}),
                        ("get_broker_capabilities", {"broker_id": "demo-orion"}),
                        ("list_entity_types", {"broker_id": "demo-orion", "tenant": "berlin"}),
                        (
                            "get_entity_type_info",
                            {
                                "broker_id": "demo-orion",
                                "type_name": "WeatherObserved",
                                "tenant": "berlin",
                            },
                        ),
                        ("list_entity_attributes", {"broker_id": "demo-orion", "tenant": "berlin"}),
                        (
                            "get_entity",
                            {
                                "broker_id": "demo-orion",
                                "entity_id": "urn:ngsi-ld:WeatherObserved:1",
                                "tenant": "berlin",
                            },
                        ),
                        (
                            "query_entities",
                            {
                                "broker_id": "demo-orion",
                                "entity_type": "WeatherObserved",
                                "tenant": "berlin",
                            },
                        ),
                        (
                            "query_temporal_entities",
                            {
                                "broker_id": "demo-orion",
                                "entity_type": "WeatherObserved",
                                "timerel": "after",
                                "time_at": "2026-01-01T00:00:00Z",
                                "tenant": "berlin",
                            },
                        ),
                        ("list_subscriptions", {"broker_id": "demo-orion", "tenant": "berlin"}),
                        (
                            "get_subscription",
                            {
                                "broker_id": "demo-orion",
                                "subscription_id": "urn:ngsi-ld:Subscription:1",
                                "tenant": "berlin",
                            },
                        ),
                        (
                            "get_recent_broker_events",
                            {"broker_id": "demo-orion", "tenant": "berlin"},
                        ),
                    ]:
                        res = await session.call_tool(tool_name, args)
                        assert res.is_error is False, f"{tool_name} failed: {res.content}"

                    # Read-only Smart Data Model resources
                    resources_res = await session.list_resources()
                    uris = {str(r.uri) for r in resources_res.resources}
                    assert "sdm://models" in uris

                    sdm_list = await session.read_resource("sdm://models")
                    parsed_models = json.loads(sdm_list.contents[0].text)
                    assert len(parsed_models["models"]) >= 4

                    sdm_one = await session.read_resource("sdm://models/WeatherObserved")
                    assert json.loads(sdm_one.contents[0].text)["model"] == "WeatherObserved"

                    # Valid geo parameters work seamlessly even when MCP SDK pre-parses JSON strings
                    good_geo = await session.call_tool(
                        "query_entities",
                        {
                            "broker_id": "demo-orion",
                            "entity_type": "WeatherObserved",
                            "tenant": "berlin",
                            "georel": "near;maxDistance==2000",
                            "geometry": "Point",
                            "coordinates": "[13.405, 52.52]",
                        },
                    )
                    assert good_geo.is_error is False, good_geo.content

                    # Invalid geo parameters fail closed with VALIDATION_FAILED
                    bad_geo = await session.call_tool(
                        "query_entities",
                        {
                            "broker_id": "demo-orion",
                            "georel": "near;maxDistance==500",
                        },
                    )
                    assert bad_geo.is_error is True
                    assert (
                        json.loads(bad_geo.content[0].text)["error"]["code"] == "VALIDATION_FAILED"
                    )


async def test_broker_webhook_push_updates_subscription_bus_and_mcp_resources() -> None:
    repo = InMemoryRepository()
    adapters = {
        BrokerVendor.ORION_LD: OrionLdAdapter(
            transport=httpx.MockTransport(lambda _: httpx.Response(200, json=[]))
        )
    }
    sdm = OfflineSmartDataModelsAdapter()
    service = ContextBridgeService(
        repository=repo,
        secret_store=EnvSecretStoreAdapter(),
        sdm_port=sdm,
        audit=StructlogAuditAdapter(),
        adapters=adapters,
    )
    import asyncio

    asyncio.get_running_loop()
    await repo.upsert_broker(
        BrokerProfile(
            broker_id="push-orion",
            installation_id="default",
            display_name="Push Orion",
            vendor=BrokerVendor.ORION_LD,
            base_url="https://orion.customer.eu",
            allowed_tenants=("berlin",),
            allowed_context_urls=(),
        )
    )
    bus = InMemorySubscriptionBus()
    published: list[str] = []

    def _capture(ev: ServerEvent) -> None:
        uri = getattr(ev, "uri", None)
        if uri:
            published.append(str(uri))

    unsub = bus.subscribe(_capture)
    mcp_server = create_mcp_server(
        service=service,
        sdm_port=sdm,
        allow_stdio_local=True,
        subscription_bus=bus,
    )
    app = create_asgi_app(
        mcp_server=mcp_server,
        http_router=create_http_router(
            service=service,
            repository=repo,
            secret_store=EnvSecretStoreAdapter(),
            adapters=adapters,
            session_manager=InMemoryDashboardSessionManager(session_secret="z" * 40),
            oidc_adapter=None,
            public_app_url="http://127.0.0.1:8000",
            mcp_public_url="http://127.0.0.1:8000/mcp",
            allowed_origins=["http://127.0.0.1:*", "http://localhost:*"],
            default_installation_id="default",
            allow_local_http_brokers=False,
        ),
        webhook_router=create_webhook_router(
            repository=repo,
            broker_webhook_secret="broker-push-secret-xyz",
            default_installation_id="default",
            subscription_bus=bus,
        ),
        allowed_hosts=["127.0.0.1:*", "localhost:*"],
        allowed_origins=["http://127.0.0.1:*", "http://localhost:*"],
    )

    try:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://127.0.0.1:8000"
            ) as client:
                bad_auth = await client.post(
                    "/webhooks/brokers/push-orion",
                    headers={"X-ContextBridge-Webhook-Secret": "wrong"},
                    json={"id": "n1", "data": []},
                )
                assert bad_auth.status_code == 401

                bad_tenant = await client.post(
                    "/webhooks/brokers/push-orion",
                    headers={
                        "X-ContextBridge-Webhook-Secret": "broker-push-secret-xyz",
                        "NGSILD-Tenant": "paris",
                    },
                    json={"id": "n1", "data": []},
                )
                assert bad_tenant.status_code == 403

                good_push = await client.post(
                    "/webhooks/brokers/push-orion",
                    headers={
                        "X-ContextBridge-Webhook-Secret": "broker-push-secret-xyz",
                        "NGSILD-Tenant": "berlin",
                    },
                    json={
                        "id": "notif-1",
                        "subscriptionId": "urn:ngsi-ld:Subscription:watch-weather",
                        "notifiedAt": "2026-12-01T10:00:00Z",
                        "data": [
                            {"id": "urn:ngsi-ld:WeatherObserved:B1", "type": "WeatherObserved"}
                        ],
                    },
                )
                assert good_push.status_code == 200
                assert good_push.json()["entity_count"] == 1
                assert "events://brokers/all" in published
                assert "events://brokers/push-orion" in published

                async with streamable_http_client(
                    "http://127.0.0.1:8000/mcp", http_client=client
                ) as (read_stream, write_stream):
                    async with ClientSession(read_stream, write_stream) as session:
                        await session.initialize()
                        ev_res = await session.read_resource("events://brokers/push-orion")
                        ev_data = json.loads(ev_res.contents[0].text)
                        assert len(ev_data["events"]) == 1
                        assert (
                            ev_data["events"][0]["entity_ids"][0]
                            == "urn:ngsi-ld:WeatherObserved:B1"
                        )
    finally:
        unsub()
