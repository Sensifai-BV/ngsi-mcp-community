"""FIWARE IoT Agent Node.js library northbound management adapter."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from contextbridge.adapters.outbound.safe_transport import outbound_transport
from contextbridge.adapters.outbound.smart_data_models import assert_safe_public_url
from contextbridge.domain import (
    CapabilitySupport,
    DomainError,
    ErrorCode,
    IoTAgentCapabilities,
    IoTAgentProfile,
    RegisteredDevice,
)
from contextbridge.infrastructure.telemetry import METRICS, inject_trace_headers, traced_span
from contextbridge.ports import BrokerCredentials, IoTAgentPort

_SENSITIVE_KEY_TOKENS = (
    "apikey",
    "api_key",
    "authorization",
    "token",
    "secret",
    "password",
)


def redact_iot_agent_secrets(obj: Any) -> Any:
    """Recursively redact IoT Agent secrets (apikey, token, secret, password, auth)."""
    if isinstance(obj, dict):
        cleaned: dict[str, Any] = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if any(tok in kl for tok in _SENSITIVE_KEY_TOKENS):
                cleaned[k] = "[REDACTED]"
            else:
                cleaned[k] = redact_iot_agent_secrets(v)
        return cleaned
    if isinstance(obj, list):
        return [redact_iot_agent_secrets(item) for item in obj]
    return obj


def _normalize_dict_tuple(raw: Any) -> tuple[dict[str, Any], ...]:
    if not isinstance(raw, list):
        return ()
    out: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, dict):
            sanitized = redact_iot_agent_secrets(item)
            if isinstance(sanitized, dict):
                out.append(sanitized)
    return tuple(out)


def _dict_to_registered_device(data: dict[str, Any]) -> RegisteredDevice:
    sanitized = redact_iot_agent_secrets(data)
    assert isinstance(sanitized, dict)
    device_id = str(sanitized.get("device_id") or sanitized.get("id") or "")
    entity_name = str(sanitized.get("entity_name") or "")
    entity_type = str(sanitized.get("entity_type") or "")
    explicit_raw = sanitized.get("explicitAttrs")
    return RegisteredDevice(
        device_id=device_id,
        entity_name=entity_name,
        entity_type=entity_type,
        protocol=str(sanitized["protocol"]) if sanitized.get("protocol") is not None else None,
        transport=str(sanitized["transport"]) if sanitized.get("transport") is not None else None,
        timezone=str(sanitized["timezone"]) if sanitized.get("timezone") is not None else None,
        attributes=_normalize_dict_tuple(sanitized.get("attributes")),
        lazy=_normalize_dict_tuple(sanitized.get("lazy")),
        commands=_normalize_dict_tuple(sanitized.get("commands")),
        static_attributes=_normalize_dict_tuple(sanitized.get("static_attributes")),
        explicit_attrs=str(explicit_raw) if explicit_raw is not None else None,
        ngsi_version=(
            str(sanitized["ngsiVersion"]) if sanitized.get("ngsiVersion") is not None else None
        ),
    )


class NodeLibIoTAgentAdapter(IoTAgentPort):
    """HTTP adapter for FIWARE IoT Agent Node.js library northbound APIs (`/iot/*`).

    Supports IoTAgent-JSON, IoTAgent-UL, IoTAgent-LwM2M, IoTAgent-LoRaWAN, and
    IoTAgent-OPCUA management endpoints with SSRF validation, W3C trace
    propagation, and mandatory redaction of ``apikey`` and credential fields.
    """

    def __init__(
        self,
        *,
        timeout_seconds: float = 10.0,
        allow_http_local: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._timeout = httpx.Timeout(timeout=timeout_seconds, connect=5.0)
        self._allow_http_local = allow_http_local
        self._transport = transport

    def _build_headers(
        self,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
    ) -> dict[str, str]:
        headers: dict[str, str] = {
            "Accept": "application/json",
            **credentials.headers,
        }
        if tenant:
            headers["Fiware-Service"] = tenant
            headers["Fiware-ServicePath"] = "/"
        return headers

    async def _request(
        self,
        profile: IoTAgentProfile,
        method: str,
        path: str,
        *,
        headers: dict[str, str],
        params: dict[str, str] | None = None,
        raise_on_status: bool = True,
    ) -> httpx.Response:
        assert_safe_public_url(profile.base_url, allow_http_local=self._allow_http_local)
        base = profile.base_url.rstrip("/")
        url = f"{base}{path}"
        vendor_label = f"iotagent-{profile.protocol.value}"
        with traced_span(
            f"iot_agent.{profile.protocol.value}.{method.upper()}",
            attributes={
                "iot_agent.id": profile.agent_id,
                "iot_agent.protocol": profile.protocol.value,
                "http.method": method.upper(),
            },
        ):
            try:
                async with httpx.AsyncClient(
                    timeout=self._timeout,
                    follow_redirects=False,
                    transport=outbound_transport(
                        self._transport, allow_http_local=self._allow_http_local
                    ),
                ) as client:
                    response = await client.request(
                        method,
                        url,
                        headers=inject_trace_headers(headers),
                        params=params,
                    )
            except httpx.TimeoutException as exc:
                METRICS.record_broker_request(vendor=vendor_label, status_code=None)
                raise DomainError(
                    code=ErrorCode.BROKER_UNAVAILABLE,
                    message=f"IoT Agent '{profile.agent_id}' timed out.",
                    retryable=True,
                    http_status=504,
                ) from exc
            except httpx.HTTPError as exc:
                METRICS.record_broker_request(vendor=vendor_label, status_code=None)
                raise DomainError(
                    code=ErrorCode.BROKER_UNAVAILABLE,
                    message=f"IoT Agent '{profile.agent_id}' connection failed.",
                    retryable=True,
                    http_status=503,
                ) from exc

            METRICS.record_broker_request(vendor=vendor_label, status_code=response.status_code)
            if raise_on_status and response.status_code >= 400:
                self._raise_mapped_error(profile, response)
            return response

    def _raise_mapped_error(self, profile: IoTAgentProfile, response: httpx.Response) -> None:
        status = response.status_code
        detail = ""
        try:
            body = response.json()
            if isinstance(body, dict):
                detail = str(body.get("message") or body.get("name") or "")[:300]
        except ValueError:
            detail = response.text[:200]

        if status == 404:
            raise DomainError(
                code=ErrorCode.NOT_FOUND,
                message=f"Resource not found on IoT Agent '{profile.agent_id}'.",
                details={"detail": detail},
                http_status=404,
            )
        if status in (401, 403):
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message=f"IoT Agent '{profile.agent_id}' rejected upstream credentials.",
                details={"upstream_status": status},
                http_status=403,
            )
        if status >= 500:
            raise DomainError(
                code=ErrorCode.BROKER_UNAVAILABLE,
                message=f"IoT Agent '{profile.agent_id}' returned upstream error {status}.",
                details={"detail": detail},
                retryable=True,
                http_status=502,
            )
        raise DomainError(
            code=ErrorCode.VALIDATION_FAILED,
            message=f"IoT Agent '{profile.agent_id}' rejected request ({status}).",
            details={"detail": detail},
            http_status=400,
        )

    async def probe_agent(
        self,
        profile: IoTAgentProfile,
        credentials: BrokerCredentials,
    ) -> tuple[IoTAgentCapabilities, str | None, dict[str, Any]]:
        headers = self._build_headers(
            credentials,
            tenant=profile.allowed_tenants[0] if profile.allowed_tenants else None,
        )
        about_resp = await self._request(
            profile,
            "GET",
            "/iot/about",
            headers=headers,
            raise_on_status=False,
        )
        about_body: dict[str, Any] = {}
        version: str | None = None
        if about_resp.status_code == 200:
            try:
                parsed = about_resp.json()
                if isinstance(parsed, dict):
                    sanitized = redact_iot_agent_secrets(parsed)
                    about_body = sanitized if isinstance(sanitized, dict) else {}
                    raw_ver = about_body.get("libVersion") or about_body.get("version")
                    version = str(raw_ver) if raw_ver is not None else None
            except ValueError:
                about_body = {}

        services_resp = await self._request(
            profile,
            "GET",
            "/iot/services",
            headers=headers,
            params={"limit": "1"},
            raise_on_status=False,
        )
        devices_resp = await self._request(
            profile,
            "GET",
            "/iot/devices",
            headers=headers,
            params={"limit": "1"},
            raise_on_status=False,
        )

        about_cap = (
            CapabilitySupport.SUPPORTED
            if about_resp.status_code == 200
            else CapabilitySupport.UNSUPPORTED
        )
        services_cap = (
            CapabilitySupport.SUPPORTED
            if services_resp.status_code == 200
            else CapabilitySupport.UNSUPPORTED
        )
        devices_cap = (
            CapabilitySupport.SUPPORTED
            if devices_resp.status_code == 200
            else CapabilitySupport.UNSUPPORTED
        )
        ngsi_version = str(about_body.get("ngsiVersion") or "v2")
        commands_cap = CapabilitySupport.NOT_TESTED
        if devices_resp.status_code == 200:
            try:
                dev_payload = devices_resp.json()
                devs = dev_payload.get("devices", []) if isinstance(dev_payload, dict) else []
                if any(isinstance(d, dict) and d.get("commands") for d in devs):
                    commands_cap = CapabilitySupport.SUPPORTED
            except ValueError:
                pass

        caps = IoTAgentCapabilities(
            about_endpoint=about_cap,
            services_api=services_cap,
            devices_api=devices_cap,
            commands_support=commands_cap,
            ngsi_version=ngsi_version,
        )
        return caps, version, about_body

    async def list_services(
        self,
        profile: IoTAgentProfile,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        headers = self._build_headers(credentials, tenant=tenant)
        capped = max(1, min(limit, 100))
        resp = await self._request(
            profile,
            "GET",
            "/iot/services",
            headers=headers,
            params={"limit": str(capped)},
        )
        payload = resp.json()
        raw_services = payload.get("services", []) if isinstance(payload, dict) else []
        return list(_normalize_dict_tuple(raw_services))

    async def list_devices(
        self,
        profile: IoTAgentProfile,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[RegisteredDevice]:
        headers = self._build_headers(credentials, tenant=tenant)
        capped = max(1, min(limit, 100))
        resp = await self._request(
            profile,
            "GET",
            "/iot/devices",
            headers=headers,
            params={"limit": str(capped), "offset": str(max(0, offset))},
        )
        payload = resp.json()
        raw_devices = payload.get("devices", []) if isinstance(payload, dict) else []
        return [_dict_to_registered_device(d) for d in raw_devices if isinstance(d, dict)]

    async def get_device(
        self,
        profile: IoTAgentProfile,
        credentials: BrokerCredentials,
        *,
        device_id: str,
        tenant: str | None,
    ) -> RegisteredDevice:
        headers = self._build_headers(credentials, tenant=tenant)
        resp = await self._request(
            profile,
            "GET",
            f"/iot/devices/{quote(device_id, safe='')}",
            headers=headers,
        )
        payload = resp.json()
        if not isinstance(payload, dict):
            raise DomainError(
                code=ErrorCode.NOT_FOUND,
                message=f"Device '{device_id}' response from '{profile.agent_id}' was malformed.",
                http_status=404,
            )
        return _dict_to_registered_device(payload)
