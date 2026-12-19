"""OpenTelemetry distributed tracing, OTLP/HTTP JSON export, and bounded metrics."""

from __future__ import annotations

import threading
import time
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import httpx
from opentelemetry import metrics, propagate, trace
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.utils import suppress_instrumentation
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import (
    MetricExporter,
    MetricExportResult,
    MetricsData,
    PeriodicExportingMetricReader,
)
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from opentelemetry.trace import Status, StatusCode

_CONFIGURED = False
_HTTPX_INSTRUMENTED = False
_TRACER_PROVIDER: TracerProvider | None = None
_METER_PROVIDER: MeterProvider | None = None

_SENSITIVE_ATTR_TOKENS = (
    "authorization",
    "token",
    "secret",
    "password",
    "cookie",
    "api_key",
    "apikey",
    "signature",
    "payload",
    "entity_json",
    "credentials",
    "headers",
)


def sanitize_span_attributes(attrs: dict[str, Any] | None) -> dict[str, str | int | float | bool]:
    """Strip or redact sensitive attributes before recording them onto OTel spans."""
    if not attrs:
        return {}
    clean: dict[str, str | int | float | bool] = {}
    for raw_k, raw_v in attrs.items():
        key = str(raw_k)
        kl = key.lower()
        if any(tok in kl for tok in _SENSITIVE_ATTR_TOKENS):
            clean[key] = "[REDACTED]"
        elif isinstance(raw_v, (bool, int, float)):
            clean[key] = raw_v
        elif raw_v is not None:
            clean[key] = str(raw_v)[:128]
    return clean


def _to_otlp_attr(key: str, val: Any) -> dict[str, Any]:
    if isinstance(val, bool):
        return {"key": key, "value": {"boolValue": val}}
    if isinstance(val, int):
        return {"key": key, "value": {"intValue": str(val)}}
    if isinstance(val, float):
        return {"key": key, "value": {"doubleValue": val}}
    return {"key": key, "value": {"stringValue": str(val)}}


class OtlpHttpJsonSpanExporter(SpanExporter):
    """Non-blocking, failure-tolerant OTLP/HTTP JSON span exporter using httpx."""

    def __init__(self, endpoint: str, *, timeout_seconds: float = 2.0) -> None:
        base = endpoint.rstrip("/")
        self._url = base if base.endswith("/v1/traces") else f"{base}/v1/traces"
        self._timeout = httpx.Timeout(timeout_seconds, connect=min(timeout_seconds, 1.5))

    def export(self, spans: Any) -> SpanExportResult:
        readable: list[ReadableSpan] = list(spans)
        if not readable:
            return SpanExportResult.SUCCESS
        resource_attrs = dict(readable[0].resource.attributes) if readable[0].resource else {}
        otlp_spans = []
        for sp in readable:
            ctx = sp.get_span_context()
            parent = sp.parent
            otlp_spans.append(
                {
                    "traceId": format(ctx.trace_id, "032x") if ctx else "0" * 32,
                    "spanId": format(ctx.span_id, "016x") if ctx else "0" * 16,
                    **(
                        {"parentSpanId": format(parent.span_id, "016x")}
                        if parent is not None
                        else {}
                    ),
                    "name": sp.name,
                    "kind": int(sp.kind.value) + 1,
                    "startTimeUnixNano": str(sp.start_time or 0),
                    "endTimeUnixNano": str(sp.end_time or sp.start_time or 0),
                    "attributes": [_to_otlp_attr(k, v) for k, v in (sp.attributes or {}).items()],
                    "status": {"code": int(sp.status.status_code.value)},
                }
            )
        payload = {
            "resourceSpans": [
                {
                    "resource": {
                        "attributes": [_to_otlp_attr(k, v) for k, v in resource_attrs.items()]
                    },
                    "scopeSpans": [
                        {
                            "scope": {"name": "contextbridge.telemetry"},
                            "spans": otlp_spans,
                        }
                    ],
                }
            ]
        }
        try:
            with suppress_instrumentation():
                with httpx.Client(timeout=self._timeout, trust_env=False) as client:
                    resp = client.post(
                        self._url,
                        headers={"Content-Type": "application/json"},
                        json=payload,
                    )
            return SpanExportResult.SUCCESS if resp.status_code < 400 else SpanExportResult.FAILURE
        except Exception:
            return SpanExportResult.FAILURE

    def shutdown(self) -> None:
        return None


class OtlpHttpJsonMetricExporter(MetricExporter):
    """Non-fatal OTLP/HTTP JSON metric exporter pushing aggregated bounded metrics."""

    def __init__(self, endpoint: str, *, timeout_seconds: float = 2.0) -> None:
        super().__init__()
        base = endpoint.rstrip("/")
        self._url = base if base.endswith("/v1/metrics") else f"{base}/v1/metrics"
        self._timeout = httpx.Timeout(timeout_seconds, connect=min(timeout_seconds, 1.5))

    def export(
        self,
        metrics_data: MetricsData,
        timeout_millis: float = 2000,
        **kwargs: Any,
    ) -> MetricExportResult:
        del timeout_millis, kwargs
        resource_metrics: list[dict[str, Any]] = []
        for rm in metrics_data.resource_metrics:
            scope_metrics: list[dict[str, Any]] = []
            for sm in rm.scope_metrics:
                metric_items: list[dict[str, Any]] = []
                for metric in sm.metrics:
                    data = metric.data
                    points = []
                    for pt in getattr(data, "data_points", ()):
                        val: Any = getattr(pt, "value", None)
                        if val is None:
                            val = getattr(pt, "sum", 0)
                        numeric_val = float(val) if isinstance(val, (int, float)) else 0.0
                        points.append(
                            {
                                "startTimeUnixNano": str(getattr(pt, "start_time_unix_nano", 0)),
                                "timeUnixNano": str(getattr(pt, "time_unix_nano", 0)),
                                "asDouble": numeric_val,
                                "attributes": [
                                    _to_otlp_attr(k, v)
                                    for k, v in (getattr(pt, "attributes", None) or {}).items()
                                ],
                            }
                        )
                    metric_items.append(
                        {
                            "name": metric.name,
                            "description": metric.description,
                            "unit": metric.unit,
                            "sum": {
                                "dataPoints": points,
                                "aggregationTemporality": 2,
                                "isMonotonic": True,
                            },
                        }
                    )
                scope_metrics.append(
                    {
                        "scope": {"name": sm.scope.name if sm.scope else "contextbridge"},
                        "metrics": metric_items,
                    }
                )
            res_attrs = dict(rm.resource.attributes) if rm.resource else {}
            resource_metrics.append(
                {
                    "resource": {"attributes": [_to_otlp_attr(k, v) for k, v in res_attrs.items()]},
                    "scopeMetrics": scope_metrics,
                }
            )
        try:
            with suppress_instrumentation():
                with httpx.Client(timeout=self._timeout, trust_env=False) as client:
                    resp = client.post(
                        self._url,
                        headers={"Content-Type": "application/json"},
                        json={"resourceMetrics": resource_metrics},
                    )
            return (
                MetricExportResult.SUCCESS if resp.status_code < 400 else MetricExportResult.FAILURE
            )
        except Exception:
            return MetricExportResult.FAILURE

    def force_flush(self, timeout_millis: float = 2000) -> bool:
        del timeout_millis
        return True

    def shutdown(self, timeout_millis: float = 2000, **kwargs: Any) -> None:
        del timeout_millis, kwargs


class BoundedMetricsRegistry:
    """Thread-safe bounded-cardinality Prometheus & OTel metric recorder."""

    _ALLOWED_DECISIONS = frozenset({"ALLOW", "DENY", "ERROR"})
    _ALLOWED_SURFACES = frozenset({"mcp_oauth2", "oidc_login", "webhook"})

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._mcp_requests: dict[tuple[str, str, str], int] = defaultdict(int)
        self._mcp_duration_sum_ms: dict[str, float] = defaultdict(float)
        self._mcp_duration_count: dict[str, int] = defaultdict(int)
        self._broker_requests: dict[tuple[str, str], int] = defaultdict(int)
        self._events_published: dict[str, int] = defaultdict(int)
        self._marketplace_calls: dict[tuple[str, str], int] = defaultdict(int)
        self._auth_checks: dict[tuple[str, str], int] = defaultdict(int)

    def _meter(self) -> metrics.Meter:
        return metrics.get_meter("contextbridge.telemetry")

    def record_mcp_request(
        self,
        *,
        action: str,
        decision: str,
        error_code: str | None,
        duration_ms: float,
    ) -> None:
        safe_action = action[:48]
        safe_dec = decision if decision in self._ALLOWED_DECISIONS else "OTHER"
        safe_err = (error_code or "NONE")[:32]
        with self._lock:
            self._mcp_requests[(safe_action, safe_dec, safe_err)] += 1
            self._mcp_duration_sum_ms[safe_action] += max(0.0, float(duration_ms))
            self._mcp_duration_count[safe_action] += 1
        meter = self._meter()
        meter.create_counter("contextbridge.mcp.requests").add(
            1, {"action": safe_action, "decision": safe_dec, "error_code": safe_err}
        )
        meter.create_histogram("contextbridge.mcp.duration_ms", unit="ms").record(
            max(0.0, float(duration_ms)), {"action": safe_action}
        )

    def record_broker_request(self, *, vendor: str, status_code: int | None) -> None:
        if status_code is None:
            status_class = "network_error"
        elif status_code < 300:
            status_class = "2xx"
        elif status_code < 500:
            status_class = "4xx"
        else:
            status_class = "5xx"
        safe_vendor = vendor[:32]
        with self._lock:
            self._broker_requests[(safe_vendor, status_class)] += 1
        self._meter().create_counter("contextbridge.broker.requests").add(
            1, {"vendor": safe_vendor, "status_class": status_class}
        )

    def record_event_published(self, *, topic: str) -> None:
        kind = "broker.notifications" if topic.startswith("broker.notifications.") else "other"
        with self._lock:
            self._events_published[kind] += 1
        self._meter().create_counter("contextbridge.event_bus.published").add(1, {"kind": kind})

    def record_marketplace_call(self, *, operation: str, outcome: str) -> None:
        safe_op = operation[:32]
        safe_out = "ok" if outcome == "ok" else "error"
        with self._lock:
            self._marketplace_calls[(safe_op, safe_out)] += 1
        self._meter().create_counter("contextbridge.marketplace.calls").add(
            1, {"operation": safe_op, "outcome": safe_out}
        )

    def record_auth_check(self, *, surface: str, outcome: str) -> None:
        safe_surface = surface if surface in self._ALLOWED_SURFACES else "other"
        safe_out = "allow" if outcome == "allow" else "deny"
        with self._lock:
            self._auth_checks[(safe_surface, safe_out)] += 1
        self._meter().create_counter("contextbridge.auth.checks").add(
            1, {"surface": safe_surface, "outcome": safe_out}
        )

    def snapshot_counts(self) -> dict[str, Any]:
        with self._lock:
            return {
                "mcp_requests": dict(self._mcp_requests),
                "broker_requests": dict(self._broker_requests),
                "events_published": dict(self._events_published),
                "marketplace_calls": dict(self._marketplace_calls),
                "auth_checks": dict(self._auth_checks),
            }

    def render_prometheus(self) -> str:
        lines: list[str] = [
            "# HELP contextbridge_mcp_requests_total Total MCP/service requests by bounded labels.",
            "# TYPE contextbridge_mcp_requests_total counter",
        ]
        with self._lock:
            for (action, decision, err), val in sorted(self._mcp_requests.items()):
                lines.append(
                    f'contextbridge_mcp_requests_total{{action="{action}",'
                    f'decision="{decision}",error_code="{err}"}} {val}'
                )
            lines.extend(
                [
                    "# HELP contextbridge_mcp_request_duration_ms_sum Total MCP latency (ms).",
                    "# TYPE contextbridge_mcp_request_duration_ms_sum counter",
                ]
            )
            for action, total in sorted(self._mcp_duration_sum_ms.items()):
                lines.append(
                    f'contextbridge_mcp_request_duration_ms_sum{{action="{action}"}} {total:.3f}'
                )
                cnt = self._mcp_duration_count[action]
                lines.append(
                    f'contextbridge_mcp_request_duration_ms_count{{action="{action}"}} {cnt}'
                )
            lines.extend(
                [
                    "# HELP contextbridge_broker_requests_total Outbound broker calls by vendor.",
                    "# TYPE contextbridge_broker_requests_total counter",
                ]
            )
            for (vendor, status_cls), val in sorted(self._broker_requests.items()):
                lines.append(
                    f'contextbridge_broker_requests_total{{vendor="{vendor}",'
                    f'status_class="{status_cls}"}} {val}'
                )
            lines.extend(
                [
                    "# HELP contextbridge_event_bus_published_total Durable events published.",
                    "# TYPE contextbridge_event_bus_published_total counter",
                ]
            )
            for kind, val in sorted(self._events_published.items()):
                lines.append(f'contextbridge_event_bus_published_total{{kind="{kind}"}} {val}')
            lines.extend(
                [
                    "# HELP contextbridge_auth_checks_total Auth boundary checks by surface.",
                    "# TYPE contextbridge_auth_checks_total counter",
                ]
            )
            for (surface, outcome), val in sorted(self._auth_checks.items()):
                lines.append(
                    f'contextbridge_auth_checks_total{{surface="{surface}",'
                    f'outcome="{outcome}"}} {val}'
                )
        return "\n".join(lines) + "\n"


METRICS = BoundedMetricsRegistry()


class _DelegatingSpanExporter(SpanExporter):
    def __init__(self) -> None:
        self.delegate: SpanExporter | None = None

    def export(self, spans: Any) -> SpanExportResult:
        if self.delegate is None:
            return SpanExportResult.SUCCESS
        return self.delegate.export(spans)

    def shutdown(self) -> None:
        if self.delegate is not None:
            self.delegate.shutdown()


class _DelegatingMetricExporter(MetricExporter):
    def __init__(self) -> None:
        super().__init__()
        self.delegate: MetricExporter | None = None

    def export(
        self,
        metrics_data: MetricsData,
        timeout_millis: float = 2000,
        **kwargs: Any,
    ) -> MetricExportResult:
        if self.delegate is None:
            return MetricExportResult.SUCCESS
        return self.delegate.export(metrics_data, timeout_millis=timeout_millis, **kwargs)

    def force_flush(self, timeout_millis: float = 2000) -> bool:
        if self.delegate is not None:
            return self.delegate.force_flush(timeout_millis=timeout_millis)
        return True

    def shutdown(self, timeout_millis: float = 2000, **kwargs: Any) -> None:
        if self.delegate is not None:
            self.delegate.shutdown(timeout_millis=timeout_millis, **kwargs)


_SPAN_DELEGATE = _DelegatingSpanExporter()
_METRIC_DELEGATE = _DelegatingMetricExporter()


def inject_trace_headers(headers: dict[str, str]) -> dict[str, str]:
    """Inject W3C traceparent/tracestate headers into outbound HTTP requests when tracing."""
    out = dict(headers)
    propagate.inject(out)
    return out


def current_trace_id_hex() -> str | None:
    """Return active W3C trace_id as 32-hex chars when inside a valid span."""
    span = trace.get_current_span()
    ctx = span.get_span_context() if span else None
    if ctx is None or not ctx.is_valid:
        return None
    return format(ctx.trace_id, "032x")


@contextmanager
def traced_span(name: str, *, attributes: dict[str, Any] | None = None) -> Iterator[trace.Span]:
    """Execute a traced block with sanitized attributes and latency/error capture."""
    tracer = trace.get_tracer("contextbridge")
    safe_attrs = sanitize_span_attributes(attributes)
    started = time.monotonic()
    with tracer.start_as_current_span(name, attributes=safe_attrs) as span:
        try:
            yield span
        except Exception as exc:
            span.record_exception(exc)
            span.set_status(Status(StatusCode.ERROR, type(exc).__name__))
            raise
        finally:
            span.set_attribute(
                "contextbridge.duration_ms", int((time.monotonic() - started) * 1000)
            )


def configure_telemetry(
    *,
    service_name: str,
    otlp_endpoint: str | None = None,
    span_exporter: SpanExporter | None = None,
    metric_exporter: MetricExporter | None = None,
    export_interval_millis: int = 5000,
    force_reconfigure: bool = False,
) -> None:
    """Initialize OTel tracer & meter providers once with swappable OTLP exporters."""
    global _CONFIGURED, _HTTPX_INSTRUMENTED, _TRACER_PROVIDER, _METER_PROVIDER
    if _CONFIGURED and not force_reconfigure:
        return

    chosen_span_exporter = span_exporter or (
        OtlpHttpJsonSpanExporter(otlp_endpoint) if otlp_endpoint else None
    )
    chosen_metric_exporter = metric_exporter or (
        OtlpHttpJsonMetricExporter(otlp_endpoint) if otlp_endpoint else None
    )
    _SPAN_DELEGATE.delegate = chosen_span_exporter
    _METRIC_DELEGATE.delegate = chosen_metric_exporter

    if not _CONFIGURED:
        resource = Resource.create({"service.name": service_name})
        tracer_provider = TracerProvider(resource=resource)
        tracer_provider.add_span_processor(
            BatchSpanProcessor(_SPAN_DELEGATE, export_timeout_millis=2000)
        )
        trace.set_tracer_provider(tracer_provider)
        _TRACER_PROVIDER = tracer_provider

        metric_reader = PeriodicExportingMetricReader(
            _METRIC_DELEGATE,
            export_interval_millis=export_interval_millis,
            export_timeout_millis=2000,
        )
        meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])
        metrics.set_meter_provider(meter_provider)
        _METER_PROVIDER = meter_provider

        if not _HTTPX_INSTRUMENTED:
            HTTPXClientInstrumentor().instrument()
            _HTTPX_INSTRUMENTED = True
        _CONFIGURED = True


def force_flush_telemetry() -> None:
    """Flush buffered OTel spans and metrics during tests or graceful shutdown."""
    if _TRACER_PROVIDER is not None:
        _TRACER_PROVIDER.force_flush(timeout_millis=2000)
    if _METER_PROVIDER is not None:
        _METER_PROVIDER.force_flush(timeout_millis=2000)
