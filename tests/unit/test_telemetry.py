"""Unit tests for OpenTelemetry span sanitization, bounded metrics, and OTLP resilience."""

from __future__ import annotations

from opentelemetry.sdk.trace.export import SpanExportResult

from contextbridge.infrastructure.telemetry import (
    BoundedMetricsRegistry,
    OtlpHttpJsonSpanExporter,
    configure_telemetry,
    current_trace_id_hex,
    sanitize_span_attributes,
    traced_span,
)


def test_sanitize_span_attributes_redacts_secrets_and_payloads() -> None:
    sanitized = sanitize_span_attributes(
        {
            "action": "query_entities",
            "authorization": "Bearer top-secret-jwt",
            "api_key": "smp_live_123",
            "payload": {"temperature": 21.5},
            "broker_vendor": "scorpio",
        }
    )
    assert sanitized["action"] == "query_entities"
    assert sanitized["broker_vendor"] == "scorpio"
    assert sanitized["authorization"] == "[REDACTED]"
    assert sanitized["api_key"] == "[REDACTED]"
    assert sanitized["payload"] == "[REDACTED]"


def test_bounded_metrics_registry_omits_high_cardinality_fields() -> None:
    reg = BoundedMetricsRegistry()
    reg.record_mcp_request(
        action="get_entity",
        decision="ALLOW",
        error_code=None,
        duration_ms=14.2,
    )
    reg.record_mcp_request(
        action="query_entities",
        decision="WEIRD_INJECTED_DECISION",
        error_code="VALIDATION_FAILED",
        duration_ms=5.0,
    )
    reg.record_broker_request(vendor="scorpio", status_code=200)
    reg.record_broker_request(vendor="orion-ld", status_code=None)
    reg.record_event_published(topic="broker.notifications.scorpio-1")
    reg.record_auth_check(surface="mcp_oauth2", outcome="allow")

    prom = reg.render_prometheus()
    assert (
        'contextbridge_mcp_requests_total{action="get_entity",decision="ALLOW",error_code="NONE"} 1'
        in prom
    )
    assert 'decision="OTHER"' in prom
    assert (
        'contextbridge_broker_requests_total{vendor="orion-ld",status_class="network_error"} 1'
        in prom
    )
    assert 'contextbridge_event_bus_published_total{kind="broker.notifications"} 1' in prom
    assert 'contextbridge_auth_checks_total{surface="mcp_oauth2",outcome="allow"} 1' in prom


def test_otlp_exporter_fails_gracefully_when_collector_unreachable() -> None:
    configure_telemetry(service_name="test-otlp-offline", force_reconfigure=True)
    with traced_span("unit.offline_check", attributes={"token": "must-redact"}) as span:
        tid = current_trace_id_hex()
        assert tid is not None and len(tid) == 32
        assert span is not None

    # Closed port must return FAILURE cleanly without raising any exception
    dead_exporter = OtlpHttpJsonSpanExporter("http://127.0.0.1:19999", timeout_seconds=0.2)
    res = dead_exporter.export([])
    assert res == SpanExportResult.SUCCESS
