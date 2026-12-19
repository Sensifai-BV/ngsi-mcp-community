"""Parameterized contract tests across Orion-LD, Stellio, and Scorpio broker adapters."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from contextbridge.adapters.outbound.ngsi_ld import (
    OrionLdAdapter,
    OrionV2Adapter,
    ScorpioAdapter,
    StellioAdapter,
)
from contextbridge.domain import (
    AggregationMethod,
    BrokerAuthMode,
    BrokerCapabilities,
    BrokerProfile,
    BrokerVendor,
    CapabilitySupport,
    DomainError,
    EntityQuery,
    ErrorCode,
    ProjectionFormat,
    TemporalEntityQuery,
    TemporalRelation,
)
from contextbridge.ports import BrokerCredentials


@pytest.mark.parametrize(
    ("vendor", "adapter_cls"),
    [
        (BrokerVendor.ORION_LD, OrionLdAdapter),
        (BrokerVendor.STELLIO, StellioAdapter),
        (BrokerVendor.SCORPIO, ScorpioAdapter),
    ],
)
async def test_query_pagination_count_and_headers_across_adapters(
    vendor: BrokerVendor,
    adapter_cls: type[Any],
) -> None:
    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(
            status_code=200,
            headers={"NGSILD-Results-Count": "5"},
            json=[
                {"id": "urn:ngsi-ld:WeatherObserved:1", "type": "WeatherObserved"},
                {"id": "urn:ngsi-ld:WeatherObserved:2", "type": "WeatherObserved"},
            ],
        )

    adapter = adapter_cls(
        allow_http_local=False,
        transport=httpx.MockTransport(handler),
    )
    profile = BrokerProfile(
        broker_id=f"{vendor.value}-test",
        installation_id="inst-1",
        display_name="Test Broker",
        vendor=vendor,
        base_url="https://broker.customer.eu",
        allowed_tenants=("eu-de",),
        allowed_context_urls=("https://uri.etsi.org/ngsi-ld/v1/ngsi-ld-core-context-v1.9.jsonld",),
        auth_mode=BrokerAuthMode.STATIC_HEADER,
        capabilities=BrokerCapabilities(
            spec_level="1.8",
            concise_option=CapabilitySupport.SUPPORTED,
            key_values_option=CapabilitySupport.SUPPORTED,
            pick_omit=CapabilitySupport.SUPPORTED,
            geo_queries=CapabilitySupport.SUPPORTED,
            scope_q=CapabilitySupport.SUPPORTED,
            count_header=CapabilitySupport.SUPPORTED,
        ),
    )
    query = EntityQuery(
        broker_id=profile.broker_id,
        tenant="eu-de",
        entity_type="WeatherObserved",
        projection=ProjectionFormat.CONCISE,
        limit=2,
        offset=0,
    )
    page = await adapter.query_entities(
        profile,
        BrokerCredentials(headers={"Authorization": "Bearer broker-svc-token"}),
        query=query,
        effective_tenant="eu-de",
    )
    assert page.returned_count == 2
    assert page.total_count == 5
    assert page.has_more is True
    assert captured_requests[0].headers["NGSILD-Tenant"] == "eu-de"
    assert 'rel="http://www.w3.org/ns/json-ld#context"' in captured_requests[0].headers["Link"]
    assert captured_requests[0].headers["Authorization"] == "Bearer broker-svc-token"


@pytest.mark.parametrize(
    ("status_code", "body", "expected_code", "expected_retryable"),
    [
        (
            404,
            {"type": "https://uri.etsi.org/ngsi-ld/errors/ResourceNotFound", "title": "Not found"},
            ErrorCode.ENTITY_NOT_FOUND,
            False,
        ),
        (
            503,
            {
                "type": "https://uri.etsi.org/ngsi-ld/errors/LdContextNotAvailable",
                "detail": "Remote @context unreachable",
            },
            ErrorCode.BROKER_UNAVAILABLE,
            True,
        ),
        (
            504,
            {"detail": "Gateway timeout"},
            ErrorCode.BROKER_UNAVAILABLE,
            True,
        ),
        (
            400,
            {"detail": "Bad query syntax"},
            ErrorCode.VALIDATION_FAILED,
            False,
        ),
    ],
)
async def test_rfc7807_error_mapping(
    status_code: int,
    body: dict[str, Any],
    expected_code: ErrorCode,
    expected_retryable: bool,
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code=status_code, json=body)

    adapter = StellioAdapter(transport=httpx.MockTransport(handler))
    profile = BrokerProfile(
        broker_id="stellio-1",
        installation_id="inst-1",
        display_name="Stellio",
        vendor=BrokerVendor.STELLIO,
        base_url="https://stellio.customer.eu",
        allowed_tenants=(),
        allowed_context_urls=(),
    )
    with pytest.raises(DomainError) as exc_info:
        await adapter.get_entity(
            profile,
            BrokerCredentials(headers={}),
            entity_id="urn:ngsi-ld:Device:1",
            tenant=None,
            pick=(),
            omit=(),
            projection="concise",
        )
    assert exc_info.value.code == expected_code
    assert exc_info.value.retryable is expected_retryable


async def test_byte_budget_truncates_multi_entity_and_rejects_oversized_single_entity() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code=200,
            json=[
                {"id": "urn:ngsi-ld:Item:1", "type": "Item", "blob": "a" * 600},
                {"id": "urn:ngsi-ld:Item:2", "type": "Item", "blob": "b" * 600},
            ],
        )

    adapter = ScorpioAdapter(transport=httpx.MockTransport(handler))
    profile = BrokerProfile(
        broker_id="scorpio-1",
        installation_id="inst-1",
        display_name="Scorpio",
        vendor=BrokerVendor.SCORPIO,
        base_url="https://scorpio.customer.eu",
        allowed_tenants=(),
        allowed_context_urls=(),
    )
    page = await adapter.query_entities(
        profile,
        BrokerCredentials(headers={}),
        query=EntityQuery(
            broker_id="scorpio-1",
            entity_type="Item",
            limit=10,
            max_response_bytes=1024,
        ),
        effective_tenant=None,
    )
    assert page.returned_count == 1
    assert page.truncated is True
    assert page.truncation_reason == "max_response_bytes_exceeded"
    assert len(json.dumps(page.entities[0]).encode("utf-8")) <= 1024

    def huge_single(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code=200,
            json=[{"id": "urn:ngsi-ld:Item:huge", "type": "Item", "blob": "x" * 1500}],
        )

    adapter_huge = ScorpioAdapter(transport=httpx.MockTransport(huge_single))
    with pytest.raises(DomainError) as exc_info:
        await adapter_huge.query_entities(
            profile,
            BrokerCredentials(headers={}),
            query=EntityQuery(
                broker_id="scorpio-1",
                entity_type="Item",
                limit=10,
                max_response_bytes=1024,
            ),
            effective_tenant=None,
        )
    assert exc_info.value.code == ErrorCode.RESPONSE_TOO_LARGE


async def test_get_entity_enforces_byte_budget() -> None:
    def huge_entity(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code=200,
            json={"id": "urn:ngsi-ld:Item:huge", "type": "Item", "blob": "y" * 300_000},
        )

    adapter = OrionLdAdapter(transport=httpx.MockTransport(huge_entity))
    profile = BrokerProfile(
        broker_id="orion-huge",
        installation_id="inst-1",
        display_name="Orion",
        vendor=BrokerVendor.ORION_LD,
        base_url="https://orion.customer.eu",
        allowed_tenants=(),
        allowed_context_urls=(),
    )
    with pytest.raises(DomainError) as exc_info:
        await adapter.get_entity(
            profile,
            BrokerCredentials(headers={}),
            entity_id="urn:ngsi-ld:Item:huge",
            tenant=None,
            pick=(),
            omit=(),
            projection="concise",
        )
    assert exc_info.value.code == ErrorCode.RESPONSE_TOO_LARGE
    assert exc_info.value.http_status == 413


async def test_temporal_and_subscription_contract_behaviors() -> None:
    seen_temporal_params: list[dict[str, str]] = []

    def scorpio_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/ngsi-ld/v1/temporal/entities":
            seen_temporal_params.append(dict(request.url.params))
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "urn:ngsi-ld:WeatherObserved:1",
                        "type": "WeatherObserved",
                        "temperature": {"type": "Property", "avg": [[12.5, "t0", "t1"]]},
                    }
                ],
            )
        if request.url.path == "/ngsi-ld/v1/subscriptions":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "urn:ngsi-ld:Subscription:1",
                        "type": "Subscription",
                        "notification": {
                            "endpoint": {
                                "uri": "https://sink.example.eu/hook",
                                "notifierInfo": [
                                    {"key": "Authorization", "value": "Bearer topsecret-123"}
                                ],
                            }
                        },
                    }
                ],
            )
        return httpx.Response(200, json={})

    scorpio = ScorpioAdapter(transport=httpx.MockTransport(scorpio_handler))
    profile = BrokerProfile(
        broker_id="scorpio-t1",
        installation_id="inst-1",
        display_name="Scorpio",
        vendor=BrokerVendor.SCORPIO,
        base_url="https://scorpio.customer.eu",
        allowed_tenants=(),
        allowed_context_urls=(),
        capabilities=BrokerCapabilities(
            spec_level="1.8",
            temporal_api=CapabilitySupport.SUPPORTED,
            subscriptions_api=CapabilitySupport.SUPPORTED,
            count_header=CapabilitySupport.SUPPORTED,
        ),
    )

    page = await scorpio.query_temporal_entities(
        profile,
        BrokerCredentials(headers={}),
        query=TemporalEntityQuery(
            broker_id="scorpio-t1",
            entity_type="WeatherObserved",
            timerel=TemporalRelation.AFTER,
            time_at="2026-01-01T00:00:00Z",
            aggr_methods=(AggregationMethod.AVG,),
            aggr_period_duration="PT1H",
        ),
        effective_tenant=None,
    )
    assert page.returned_count == 1
    assert "count" not in seen_temporal_params[-1]
    assert seen_temporal_params[-1]["options"] == "aggregatedValues"

    subs = await scorpio.list_subscriptions(
        profile,
        BrokerCredentials(headers={}),
        tenant=None,
        limit=10,
        offset=0,
        max_response_bytes=65536,
    )
    assert subs.returned_count == 1
    notifier = subs.entities[0]["notification"]["endpoint"]["notifierInfo"]  # type: ignore[index]
    assert notifier[0]["value"] == "[REDACTED]"

    def stellio_no_subs(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/ngsi-ld/v1/subscriptions":
            return httpx.Response(
                500,
                json={"title": "NoResourceFoundException: 404 NOT_FOUND"},
            )
        if request.url.path == "/ngsi-ld/v1/temporal/entities":
            return httpx.Response(200, json=[])
        return httpx.Response(200, json={})

    stellio = StellioAdapter(transport=httpx.MockTransport(stellio_no_subs))
    caps, _ = await stellio.probe_capabilities(profile, BrokerCredentials(headers={}))
    assert caps.temporal_api == CapabilitySupport.SUPPORTED
    assert caps.subscriptions_api == CapabilitySupport.UNSUPPORTED


async def test_orion_v2_and_quantumleap_contract_behaviors() -> None:
    seen_requests: list[tuple[str, str, dict[str, str], dict[str, str], Any]] = []

    def v2_handler(request: httpx.Request) -> httpx.Response:
        body: Any = None
        if request.content:
            body = json.loads(request.content.decode("utf-8"))
        seen_requests.append(
            (
                request.method,
                str(request.url.copy_with(query=None)),
                dict(request.url.params),
                dict(request.headers),
                body,
            )
        )
        if request.url.path == "/version":
            return httpx.Response(200, json={"orion": {"version": "3.11.0"}})
        if request.url.path == "/v2/version":
            return httpx.Response(200, json={"version": "1.0.0"})
        if request.url.path == "/v2/types":
            return httpx.Response(
                200,
                json=[{"type": "AirQuality", "attrs": {"pm25": {}, "location": {}}, "count": 4}],
            )
        if request.url.path == "/v2/entities" and request.method == "GET":
            return httpx.Response(
                200,
                headers={"Fiware-Total-Count": "1"},
                json=[{"id": "aq-1", "type": "AirQuality", "pm25": {"value": 12.4}}],
            )
        if request.url.path == "/v2/entities" and str(request.url).startswith("https://ql.eu"):
            return httpx.Response(
                200,
                json={"entityId": "aq-1", "attributes": [{"attrName": "pm25", "values": [12.4]}]},
            )
        if request.url.path == "/v2/subscriptions":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": "sub-v2-1",
                        "notification": {
                            "httpCustom": {
                                "url": "https://sink.eu/hook",
                                "headers": {"Authorization": "Bearer secret-v2"},
                            }
                        },
                    }
                ],
            )
        return httpx.Response(204)

    v2 = OrionV2Adapter(transport=httpx.MockTransport(v2_handler))
    profile = BrokerProfile(
        broker_id="orion-v2-berlin",
        installation_id="inst-1",
        display_name="Legacy Orion Berlin",
        vendor=BrokerVendor.ORION_V2,
        base_url="https://orion-v2.eu",
        temporal_base_url="https://ql.eu",
        allowed_tenants=("berlin",),
        allowed_context_urls=(),
        allow_writes=True,
    )
    caps, ver = await v2.probe_capabilities(profile, BrokerCredentials(headers={}))
    assert caps.spec_level == "NGSI-v2"
    assert ver == "3.11.0"
    assert caps.temporal_api == CapabilitySupport.SUPPORTED
    assert caps.subscriptions_api == CapabilitySupport.SUPPORTED

    page = await v2.query_entities(
        profile,
        BrokerCredentials(headers={}),
        query=EntityQuery(
            broker_id="orion-v2-berlin",
            entity_type="AirQuality",
            georel="near;maxDistance==1500",
            geometry="Point",
            coordinates="[13.405, 52.52]",
        ),
        effective_tenant="berlin",
    )
    assert page.total_count == 1
    assert seen_requests[-1][2]["coords"] == "52.52,13.405"
    assert seen_requests[-1][3]["fiware-service"] == "berlin"

    tpage = await v2.query_temporal_entities(
        profile,
        BrokerCredentials(headers={}),
        query=TemporalEntityQuery(
            broker_id="orion-v2-berlin",
            entity_type="AirQuality",
            timerel=TemporalRelation.AFTER,
            time_at="2026-01-01T00:00:00Z",
            aggr_methods=(AggregationMethod.AVG,),
            aggr_period_duration="PT1H",
        ),
        effective_tenant="berlin",
    )
    assert tpage.returned_count == 1
    assert seen_requests[-1][1].startswith("https://ql.eu/v2/entities")
    assert seen_requests[-1][2]["aggrMethod"] == "avg"
    assert seen_requests[-1][2]["aggrPeriod"] == "hour"

    subs = await v2.list_subscriptions(
        profile,
        BrokerCredentials(headers={}),
        tenant="berlin",
        limit=10,
        offset=0,
        max_response_bytes=65536,
    )
    assert (
        subs.entities[0]["notification"]["httpCustom"]["headers"]["Authorization"] == "[REDACTED]"  # type: ignore[index]
    )

    await v2.upsert_entity(
        profile,
        BrokerCredentials(headers={}),
        entity={"id": "aq-2", "type": "AirQuality", "@context": "https://example.org", "pm25": 9},
        tenant="berlin",
    )
    assert "@context" not in seen_requests[-1][4]
    assert seen_requests[-1][2]["options"] == "upsert"
