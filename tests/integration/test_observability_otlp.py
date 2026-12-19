"""Integration test verifying live OTLP/HTTP trace & metric export + /metrics endpoint."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import httpx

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
from contextbridge.domain import BrokerProfile, BrokerVendor, Principal
from contextbridge.infrastructure.logging import StructlogAuditAdapter
from contextbridge.infrastructure.telemetry import (
    METRICS,
    OtlpHttpJsonMetricExporter,
    OtlpHttpJsonSpanExporter,
    configure_telemetry,
    force_flush_telemetry,
    traced_span,
)


async def test_otlp_collector_receives_end_to_end_traces_metrics_and_prometheus_endpoint() -> None:
    received_traces: list[dict[str, Any]] = []
    received_metrics: list[dict[str, Any]] = []

    class _CollectorHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            body = json.loads(raw.decode("utf-8"))
            if self.path == "/v1/traces":
                received_traces.append(body)
            elif self.path == "/v1/metrics":
                received_metrics.append(body)
            self.send_response(200)
            self.end_headers()

        def log_message(self, _format: str, *_args: Any) -> None:
            return None

    server = HTTPServer(("127.0.0.1", 0), _CollectorHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        endpoint = f"http://127.0.0.1:{port}"
        configure_telemetry(
            service_name="sensifai-ngsi-mcp-test",
            span_exporter=OtlpHttpJsonSpanExporter(endpoint),
            metric_exporter=OtlpHttpJsonMetricExporter(endpoint),
            export_interval_millis=60_000,
            force_reconfigure=True,
        )

        observed_headers: list[dict[str, str]] = []

        def broker_handler(request: httpx.Request) -> httpx.Response:
            observed_headers.append({k.lower(): v for k, v in request.headers.items()})
            return httpx.Response(200, json={"id": "urn:ngsi-ld:Sensor:1", "type": "Sensor"})

        repo = InMemoryRepository()
        await repo.upsert_broker(
            BrokerProfile(
                broker_id="b-otel",
                installation_id="inst-otel",
                display_name="OTel Broker",
                vendor=BrokerVendor.ORION_LD,
                base_url="https://orion.customer.eu",
                allowed_tenants=(),
                allowed_context_urls=(),
            )
        )
        sdm = OfflineSmartDataModelsAdapter()
        secret_store = EnvSecretStoreAdapter()
        service = ContextBridgeService(
            repository=repo,
            secret_store=secret_store,
            sdm_port=sdm,
            audit=StructlogAuditAdapter(),
            adapters={
                BrokerVendor.ORION_LD: OrionLdAdapter(transport=httpx.MockTransport(broker_handler))
            },
        )
        principal = Principal(
            subject="otel-user",
            issuer="https://auth.sensifai.com/oidc",
            client_id="cli",
            installation_id="inst-otel",
            scopes=frozenset({"ngsi:read"}),
        )
        with traced_span("mcp.tool.get_entity", attributes={"authorization": "Bearer secret-jwt"}):
            entity = await service.get_entity(
                principal=principal,
                broker_id="b-otel",
                entity_id="urn:ngsi-ld:Sensor:1",
            )
        assert entity["id"] == "urn:ngsi-ld:Sensor:1"
        audits = await repo.list_audit_events("inst-otel", limit=5)
        assert audits[0].trace_id is not None and len(audits[0].trace_id) == 32
        assert any("traceparent" in hdrs for hdrs in observed_headers)

        force_flush_telemetry()

        assert len(received_traces) >= 1
        exported_spans = [
            sp
            for batch in received_traces
            for rs in batch["resourceSpans"]
            for ss in rs["scopeSpans"]
            for sp in ss["spans"]
        ]
        span_names = {sp["name"] for sp in exported_spans}
        target_spans = {
            "mcp.tool.get_entity",
            "service.resolve_context",
            "broker.orion-ld.GET",
        }
        assert target_spans.issubset(span_names)
        trace_ids = {sp["traceId"] for sp in exported_spans if sp["name"] in target_spans}
        assert trace_ids == {audits[0].trace_id}

        # Secret attribute was redacted before export
        mcp_span = next(sp for sp in exported_spans if sp["name"] == "mcp.tool.get_entity")
        auth_attr = next(a for a in mcp_span["attributes"] if a["key"] == "authorization")
        assert auth_attr["value"]["stringValue"] == "[REDACTED]"

        assert len(received_metrics) >= 1

        # Verify /metrics endpoint returns Prometheus exposition format
        app = create_asgi_app(
            mcp_server=create_mcp_server(service=service, sdm_port=sdm, allow_stdio_local=True),
            http_router=create_http_router(
                service=service,
                repository=repo,
                secret_store=secret_store,
                adapters={},
                session_manager=InMemoryDashboardSessionManager(session_secret="k" * 40),
                oidc_adapter=None,
                public_app_url="https://ngsi-mcp.sensifai.com",
                mcp_public_url="https://ngsi-mcp.sensifai.com/mcp",
                allowed_origins=["https://ngsi-mcp.sensifai.com"],
                default_installation_id="inst-otel",
                allow_local_http_brokers=False,
            ),
            webhook_router=create_webhook_router(
                repository=repo,
            ),
            allowed_hosts=["ngsi-mcp.sensifai.com"],
            allowed_origins=["https://ngsi-mcp.sensifai.com"],
        )
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="https://ngsi-mcp.sensifai.com",
            ) as client:
                m_resp = await client.get("/metrics")
                assert m_resp.status_code == 200
                assert "contextbridge_mcp_requests_total" in m_resp.text
                assert METRICS.snapshot_counts()["mcp_requests"]

        # Dead/unreachable collector must never fail normal reads
        configure_telemetry(
            service_name="sensifai-ngsi-mcp-test",
            otlp_endpoint="http://127.0.0.1:19998",
            force_reconfigure=True,
        )
        res_degraded = await service.get_entity(
            principal=principal,
            broker_id="b-otel",
            entity_id="urn:ngsi-ld:Sensor:1",
        )
        assert res_degraded["id"] == "urn:ngsi-ld:Sensor:1"
        force_flush_telemetry()
    finally:
        # Reset provider to non-exporting after test so dead server does not interfere later
        configure_telemetry(service_name="sensifai-ngsi-mcp", force_reconfigure=True)
        server.shutdown()
        server.server_close()
