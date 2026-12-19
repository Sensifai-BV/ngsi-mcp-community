"""Shared NGSI-LD HTTP transport, error normalization, and payload bounding."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote

import httpx

from contextbridge.adapters.outbound.safe_transport import outbound_transport
from contextbridge.adapters.outbound.smart_data_models import (
    ETSI_CORE_CONTEXT_V19,
    assert_safe_public_url,
)
from contextbridge.domain import (
    DEFAULT_MAX_RESPONSE_BYTES,
    BrokerCapabilities,
    BrokerProfile,
    CapabilitySupport,
    DomainError,
    EntityQuery,
    EntityResultPage,
    ErrorCode,
    ProjectionFormat,
    TemporalEntityQuery,
)
from contextbridge.infrastructure.telemetry import METRICS, inject_trace_headers, traced_span
from contextbridge.ports import BrokerCredentials


def path_segment(value: str) -> str:
    """Percent-encode one URL path segment (entity id, type, subscription id).

    Ids are caller-supplied: without encoding, ``../subscriptions/x#`` would be normalised by the
    HTTP client into a different resource and bypass per-operation permission gates.
    """
    cleaned = value.strip()
    if not cleaned or cleaned in {".", ".."} or any(ord(ch) < 0x20 for ch in cleaned):
        raise DomainError(
            code=ErrorCode.VALIDATION_FAILED,
            message="Identifier is empty or contains forbidden characters.",
            http_status=400,
        )
    return quote(cleaned, safe=":")


_SUB_SENSITIVE_KEY_TOKENS = (
    "authorization",
    "token",
    "secret",
    "password",
    "apikey",
    "api_key",
    "key",
)


def _sanitize_subscription_dict(obj: Any) -> Any:
    """Redact credential headers/tokens stored inside NGSI-LD subscription endpoints."""
    if isinstance(obj, dict):
        sanitized: dict[str, Any] = {}
        key_val = obj.get("key")
        for k, v in obj.items():
            kl = str(k).lower()
            if (
                k == "value"
                and isinstance(key_val, str)
                and any(tok in key_val.lower() for tok in _SUB_SENSITIVE_KEY_TOKENS)
            ):
                sanitized[k] = "[REDACTED]"
            elif any(tok in kl for tok in _SUB_SENSITIVE_KEY_TOKENS) and k not in (
                "key",
                "entityInfo",
            ):
                sanitized[k] = "[REDACTED]"
            else:
                sanitized[k] = _sanitize_subscription_dict(v)
        return sanitized
    if isinstance(obj, list):
        return [_sanitize_subscription_dict(item) for item in obj]
    return obj


class BaseNgsiLdAdapter:
    """Base NGSI-LD HTTP client shared by vendor-specific broker adapters.

    Vendor adapters subclass this to declare exact capability profiles, readiness/info
    probes, and vendor-specific query/option adjustments without erasing broker differences.
    """

    _supports_temporal_count: bool = True

    def __init__(
        self,
        *,
        timeout_seconds: float = 15.0,
        allow_http_local: bool = False,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._timeout = httpx.Timeout(timeout=timeout_seconds, connect=5.0)
        self._allow_http_local = allow_http_local
        self._transport = transport

    def _build_headers(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        accept: str = "application/json",
        include_link_context: bool = True,
    ) -> dict[str, str]:
        headers: dict[str, str] = {
            "Accept": accept,
            **credentials.headers,
        }
        if tenant:
            headers["NGSILD-Tenant"] = tenant
        if include_link_context:
            ctx_url = (
                profile.allowed_context_urls[0]
                if profile.allowed_context_urls
                else ETSI_CORE_CONTEXT_V19
            )
            headers["Link"] = (
                f'<{ctx_url}>; rel="http://www.w3.org/ns/json-ld#context"; '
                'type="application/ld+json"'
            )
        return headers

    async def _request(
        self,
        profile: BrokerProfile,
        method: str,
        path: str,
        *,
        headers: dict[str, str],
        params: dict[str, str] | None = None,
        json_body: Any = None,
        raise_on_status: bool = True,
    ) -> httpx.Response:
        assert_safe_public_url(profile.base_url, allow_http_local=self._allow_http_local)
        base = profile.base_url.rstrip("/")
        url = f"{base}{path}"
        with traced_span(
            f"broker.{profile.vendor.value}.{method.upper()}",
            attributes={"broker.vendor": profile.vendor.value, "http.method": method.upper()},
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
                        json=json_body,
                    )
            except httpx.TimeoutException as exc:
                METRICS.record_broker_request(vendor=profile.vendor.value, status_code=None)
                raise DomainError(
                    code=ErrorCode.BROKER_UNAVAILABLE,
                    message=f"Broker '{profile.broker_id}' timed out.",
                    retryable=True,
                    http_status=504,
                ) from exc
            except httpx.HTTPError as exc:
                METRICS.record_broker_request(vendor=profile.vendor.value, status_code=None)
                raise DomainError(
                    code=ErrorCode.BROKER_UNAVAILABLE,
                    message=f"Broker '{profile.broker_id}' connection failed.",
                    retryable=True,
                    http_status=503,
                ) from exc

            METRICS.record_broker_request(
                vendor=profile.vendor.value, status_code=response.status_code
            )
            if raise_on_status and response.status_code >= 400:
                self._raise_mapped_error(profile, response)
            return response

    def _raise_mapped_error(self, profile: BrokerProfile, response: httpx.Response) -> None:
        status = response.status_code
        detail = ""
        error_type = ""
        try:
            body = response.json()
            if isinstance(body, dict):
                detail = str(body.get("detail") or body.get("title") or "")[:300]
                error_type = str(body.get("type") or "")
        except ValueError:
            detail = response.text[:200]

        if status == 404:
            raise DomainError(
                code=ErrorCode.ENTITY_NOT_FOUND,
                message=detail or f"Resource not found on broker '{profile.broker_id}'.",
                http_status=404,
                details={"upstream_status": status, "ngsi_type": error_type},
            )
        if status in (401, 403):
            raise DomainError(
                code=ErrorCode.BROKER_UNAVAILABLE,
                message=f"Upstream broker '{profile.broker_id}' rejected credentials ({status}).",
                http_status=502,
                details={"upstream_status": status},
            )
        if status == 400:
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message=detail or f"Broker '{profile.broker_id}' rejected query parameters.",
                http_status=400,
                details={"upstream_status": status, "ngsi_type": error_type},
            )
        if status in (503, 504) or "LdContextNotAvailable" in error_type:
            raise DomainError(
                code=ErrorCode.BROKER_UNAVAILABLE,
                message=detail or f"Broker '{profile.broker_id}' returned {status}.",
                retryable=True,
                http_status=503,
                details={"upstream_status": status, "ngsi_type": error_type},
            )
        raise DomainError(
            code=ErrorCode.UPSTREAM_ERROR,
            message=detail or f"Broker '{profile.broker_id}' error ({status}).",
            retryable=status >= 500,
            http_status=502,
            details={"upstream_status": status, "ngsi_type": error_type},
        )

    async def _probe_get(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        path: str,
        *,
        include_link_context: bool = True,
    ) -> bool:
        """Probe an endpoint or query option non-destructively.

        Propagates connectivity/auth/SSRF failures (`BROKER_UNAVAILABLE`, `SSRF_BLOCKED`)
        while treating 400/404/501 feature-rejection errors as unsupported (False).
        """
        headers = self._build_headers(
            profile,
            credentials,
            tenant=None,
            include_link_context=include_link_context,
        )
        try:
            resp = await self._request(profile, "GET", path, headers=headers)
            return resp.status_code == 200
        except DomainError as exc:
            if exc.code in (
                ErrorCode.ENTITY_NOT_FOUND,
                ErrorCode.VALIDATION_FAILED,
                ErrorCode.CAPABILITY_UNSUPPORTED,
            ):
                return False
            # 501 Invalid Attribute Type / Not Implemented comes back as UPSTREAM_ERROR;
            # Stellio standalone search-service returns 500 NoResourceFoundException
            # for /ngsi-ld/v1/subscriptions.
            upstream_status = (exc.details or {}).get("upstream_status")
            if upstream_status in (400, 404, 405, 501):
                return False
            if upstream_status == 500 and (
                "NoResourceFoundException" in exc.message or "No static resource" in exc.message
            ):
                return False
            raise

    async def _probe_temporal_and_subscriptions(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
    ) -> tuple[CapabilitySupport, CapabilitySupport]:
        """Probe P1 Temporal API and Subscriptions read endpoints non-destructively."""
        temporal_ok = await self._probe_get(
            profile,
            credentials,
            "/ngsi-ld/v1/temporal/entities?type=NonExistentProbeType&timerel=after&timeAt=1970-01-01T00:00:00Z&limit=1",
        )
        subs_ok = await self._probe_get(
            profile,
            credentials,
            "/ngsi-ld/v1/subscriptions?limit=1",
        )
        return (
            CapabilitySupport.SUPPORTED if temporal_ok else CapabilitySupport.UNSUPPORTED,
            CapabilitySupport.SUPPORTED if subs_ok else CapabilitySupport.UNSUPPORTED,
        )

    @staticmethod
    def _normalize_metadata_list(
        raw: Any,
        *,
        list_key: str,
        single_type: str,
        item_key: str,
    ) -> list[dict[str, Any]]:
        """Normalize EntityTypeList / AttributeList / single JSON-LD object responses."""
        items: list[dict[str, Any]] = []
        if isinstance(raw, dict):
            if raw.get("type") == single_type or item_key in raw:
                items.append(raw)
            else:
                seq = raw.get(list_key, [])
                if isinstance(seq, str):
                    items.append({item_key: seq})
                elif isinstance(seq, list):
                    for entry in seq:
                        if isinstance(entry, str):
                            items.append({item_key: entry})
                        elif isinstance(entry, dict):
                            items.append(entry)
        elif isinstance(raw, list):
            for entry in raw:
                if isinstance(entry, dict):
                    items.append(entry)
                elif isinstance(entry, str):
                    items.append({item_key: entry})
        return items

    async def list_types(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        keyword: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        headers = self._build_headers(profile, credentials, tenant=tenant)
        resp = await self._request(
            profile,
            "GET",
            "/ngsi-ld/v1/types",
            headers=headers,
            params={"details": "true"},
        )
        items = self._normalize_metadata_list(
            resp.json(),
            list_key="typeList",
            single_type="EntityType",
            item_key="typeName",
        )
        if keyword and keyword.strip():
            needle = keyword.strip().lower()
            items = [
                item
                for item in items
                if needle in str(item.get("typeName") or item.get("id") or "").lower()
            ]
        return items[:limit]

    async def get_type_info(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        type_name: str,
        tenant: str | None,
    ) -> dict[str, Any]:
        headers = self._build_headers(profile, credentials, tenant=tenant)
        resp = await self._request(
            profile,
            "GET",
            f"/ngsi-ld/v1/types/{path_segment(type_name)}",
            headers=headers,
        )
        data = resp.json()
        return data if isinstance(data, dict) else {"raw": data}

    async def list_attributes(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        keyword: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        headers = self._build_headers(profile, credentials, tenant=tenant)
        resp = await self._request(
            profile,
            "GET",
            "/ngsi-ld/v1/attributes",
            headers=headers,
            params={"details": "true"},
        )
        items = self._normalize_metadata_list(
            resp.json(),
            list_key="attributeList",
            single_type="Attribute",
            item_key="attributeName",
        )
        if keyword and keyword.strip():
            needle = keyword.strip().lower()
            items = [
                item
                for item in items
                if needle in str(item.get("attributeName") or item.get("id") or "").lower()
            ]
        return items[:limit]

    def _apply_projection_params(
        self,
        params: dict[str, str],
        projection: str,
        capabilities: BrokerCapabilities,
    ) -> str:
        accept = "application/json"
        if projection == ProjectionFormat.GEOJSON.value:
            accept = "application/geo+json"
        elif projection == ProjectionFormat.CONCISE.value:
            if capabilities.concise_option in (
                CapabilitySupport.SUPPORTED,
                CapabilitySupport.PARTIAL,
            ):
                params["options"] = "concise"
            elif capabilities.key_values_option == CapabilitySupport.SUPPORTED:
                params["options"] = "keyValues"
        elif projection == ProjectionFormat.KEY_VALUES.value:
            params["options"] = "keyValues"
        return accept

    async def get_entity(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        entity_id: str,
        tenant: str | None,
        pick: tuple[str, ...],
        omit: tuple[str, ...],
        projection: str,
    ) -> dict[str, Any]:
        params: dict[str, str] = {}
        if pick:
            if profile.capabilities.is_supported("pick_omit"):
                params["pick"] = ",".join(pick)
            else:
                params["attrs"] = ",".join(pick)
        elif omit and profile.capabilities.is_supported("pick_omit"):
            params["omit"] = ",".join(omit)

        accept = self._apply_projection_params(params, projection, profile.capabilities)
        headers = self._build_headers(profile, credentials, tenant=tenant, accept=accept)
        resp = await self._request(
            profile,
            "GET",
            f"/ngsi-ld/v1/entities/{path_segment(entity_id)}",
            headers=headers,
            params=params or None,
        )
        data = resp.json()
        if not isinstance(data, dict):
            raise DomainError(
                code=ErrorCode.UPSTREAM_ERROR,
                message="Unexpected non-object entity response from broker.",
                http_status=502,
            )
        encoded_len = len(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        )
        if encoded_len > DEFAULT_MAX_RESPONSE_BYTES:
            raise DomainError(
                code=ErrorCode.RESPONSE_TOO_LARGE,
                message=(
                    "Entity payload exceeds max_response_bytes; narrow attributes via pick/attrs."
                ),
                http_status=413,
            )
        return data

    async def query_entities(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        query: EntityQuery,
        effective_tenant: str | None,
    ) -> EntityResultPage:
        params: dict[str, str] = {
            "limit": str(query.limit),
            "offset": str(query.offset),
        }
        if query.include_count and profile.capabilities.is_supported("count_header"):
            params["count"] = "true"
        if query.entity_type:
            params["type"] = query.entity_type
        if query.id_pattern:
            params["idPattern"] = query.id_pattern
        if query.q:
            params["q"] = query.q
        if query.scope_q:
            params["scopeQ"] = query.scope_q
        if query.georel and query.geometry and query.coordinates:
            params["georel"] = query.georel
            params["geometry"] = query.geometry
            params["coordinates"] = query.coordinates

        if query.pick:
            if profile.capabilities.is_supported("pick_omit"):
                params["pick"] = ",".join(query.pick)
            else:
                params["attrs"] = ",".join(query.pick)
        elif query.omit and profile.capabilities.is_supported("pick_omit"):
            params["omit"] = ",".join(query.omit)

        accept = self._apply_projection_params(params, query.projection.value, profile.capabilities)
        headers = self._build_headers(profile, credentials, tenant=effective_tenant, accept=accept)
        resp = await self._request(
            profile,
            "GET",
            "/ngsi-ld/v1/entities",
            headers=headers,
            params=params,
        )
        raw = resp.json()
        if isinstance(raw, dict) and raw.get("type") == "FeatureCollection":
            entities_raw = raw.get("features", [])
        elif isinstance(raw, list):
            entities_raw = raw
        else:
            entities_raw = []

        total_count: int | None = None
        count_hdr = resp.headers.get("NGSILD-Results-Count")
        if count_hdr is not None and count_hdr.isdigit():
            total_count = int(count_hdr)

        bounded, truncated, reason = self._enforce_byte_budget(
            entities_raw, max_bytes=query.max_response_bytes
        )
        has_more = (total_count is not None and (query.offset + len(bounded)) < total_count) or len(
            entities_raw
        ) >= query.limit
        return EntityResultPage(
            entities=tuple(bounded),
            returned_count=len(bounded),
            total_count=total_count,
            offset=query.offset,
            limit=query.limit,
            has_more=has_more,
            truncated=truncated,
            truncation_reason=reason,
        )

    async def query_temporal_entities(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        query: TemporalEntityQuery,
        effective_tenant: str | None,
    ) -> EntityResultPage:
        params: dict[str, str] = {}
        is_single = query.entity_id is not None and query.entity_id.strip() != ""
        if not is_single:
            params["limit"] = str(query.limit)
            params["offset"] = str(query.offset)
            if (
                query.include_count
                and self._supports_temporal_count
                and profile.capabilities.is_supported("count_header")
            ):
                params["count"] = "true"
            if query.entity_type:
                params["type"] = query.entity_type
            if query.id_pattern:
                params["idPattern"] = query.id_pattern
            if query.q:
                params["q"] = query.q
            if query.scope_q:
                params["scopeQ"] = query.scope_q
            if query.georel and query.geometry and query.coordinates:
                params["georel"] = query.georel
                params["geometry"] = query.geometry
                params["coordinates"] = query.coordinates

        if query.attrs:
            params["attrs"] = ",".join(query.attrs)
        if query.timerel is not None:
            params["timerel"] = query.timerel.value
        if query.time_at:
            params["timeAt"] = query.time_at
        if query.end_time_at:
            params["endTimeAt"] = query.end_time_at
        if query.timeproperty:
            params["timeproperty"] = query.timeproperty
        if query.last_n is not None:
            params["lastN"] = str(query.last_n)
        if query.aggr_methods:
            params["options"] = "aggregatedValues"
            params["aggrMethods"] = ",".join(m.value for m in query.aggr_methods)
            if query.aggr_period_duration:
                params["aggrPeriodDuration"] = query.aggr_period_duration

        path = (
            f"/ngsi-ld/v1/temporal/entities/{path_segment(query.entity_id)}"
            if is_single and query.entity_id is not None
            else "/ngsi-ld/v1/temporal/entities"
        )
        headers = self._build_headers(profile, credentials, tenant=effective_tenant)
        resp = await self._request(
            profile,
            "GET",
            path,
            headers=headers,
            params=params or None,
        )
        raw = resp.json()
        if is_single:
            entities_raw = [raw] if isinstance(raw, dict) else []
        elif isinstance(raw, list):
            entities_raw = raw
        else:
            entities_raw = []

        total_count: int | None = None
        count_hdr = resp.headers.get("NGSILD-Results-Count")
        if count_hdr is not None and count_hdr.isdigit():
            total_count = int(count_hdr)

        bounded, truncated, reason = self._enforce_byte_budget(
            entities_raw, max_bytes=query.max_response_bytes
        )
        has_more = (
            False
            if is_single
            else (
                (total_count is not None and (query.offset + len(bounded)) < total_count)
                or len(entities_raw) >= query.limit
            )
        )
        return EntityResultPage(
            entities=tuple(bounded),
            returned_count=len(bounded),
            total_count=total_count,
            offset=0 if is_single else query.offset,
            limit=1 if is_single else query.limit,
            has_more=has_more,
            truncated=truncated,
            truncation_reason=reason,
        )

    async def list_subscriptions(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        limit: int,
        offset: int,
        max_response_bytes: int,
    ) -> EntityResultPage:
        params: dict[str, str] = {"limit": str(limit), "offset": str(offset)}
        if profile.capabilities.is_supported("count_header"):
            params["count"] = "true"
        headers = self._build_headers(profile, credentials, tenant=tenant)
        resp = await self._request(
            profile,
            "GET",
            "/ngsi-ld/v1/subscriptions",
            headers=headers,
            params=params,
        )
        raw = resp.json()
        items = (
            [_sanitize_subscription_dict(item) for item in raw if isinstance(item, dict)]
            if isinstance(raw, list)
            else []
        )
        total_count: int | None = None
        count_hdr = resp.headers.get("NGSILD-Results-Count")
        if count_hdr is not None and count_hdr.isdigit():
            total_count = int(count_hdr)
        bounded, truncated, reason = self._enforce_byte_budget(items, max_bytes=max_response_bytes)
        has_more = (total_count is not None and (offset + len(bounded)) < total_count) or len(
            items
        ) >= limit
        return EntityResultPage(
            entities=tuple(bounded),
            returned_count=len(bounded),
            total_count=total_count,
            offset=offset,
            limit=limit,
            has_more=has_more,
            truncated=truncated,
            truncation_reason=reason,
        )

    async def get_subscription(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        subscription_id: str,
        tenant: str | None,
    ) -> dict[str, Any]:
        headers = self._build_headers(profile, credentials, tenant=tenant)
        resp = await self._request(
            profile,
            "GET",
            f"/ngsi-ld/v1/subscriptions/{path_segment(subscription_id)}",
            headers=headers,
        )
        raw = resp.json()
        if not isinstance(raw, dict):
            raise DomainError(
                code=ErrorCode.UPSTREAM_ERROR,
                message="Unexpected non-object subscription response from broker.",
                http_status=502,
            )
        sanitized: dict[str, Any] = _sanitize_subscription_dict(raw)
        encoded_len = len(
            json.dumps(sanitized, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        )
        if encoded_len > DEFAULT_MAX_RESPONSE_BYTES:
            raise DomainError(
                code=ErrorCode.RESPONSE_TOO_LARGE,
                message="Subscription payload exceeds max_response_bytes.",
                http_status=413,
            )
        return sanitized

    def _build_write_headers(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        has_inline_context: bool,
    ) -> dict[str, str]:
        headers = self._build_headers(
            profile,
            credentials,
            tenant=tenant,
            include_link_context=not has_inline_context,
        )
        headers["Content-Type"] = (
            "application/ld+json" if has_inline_context else "application/json"
        )
        return headers

    async def upsert_entity(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        entity: dict[str, Any],
        tenant: str | None,
    ) -> dict[str, Any]:
        entity_id = str(entity["id"])
        has_ctx = "@context" in entity
        headers = self._build_write_headers(
            profile, credentials, tenant=tenant, has_inline_context=has_ctx
        )
        resp = await self._request(
            profile,
            "POST",
            "/ngsi-ld/v1/entities",
            headers=headers,
            json_body=entity,
            raise_on_status=False,
        )
        if resp.status_code == 409:
            patch_body = {k: v for k, v in entity.items() if k not in ("id", "type")}
            await self._request(
                profile,
                "PATCH",
                f"/ngsi-ld/v1/entities/{path_segment(entity_id)}/attrs",
                headers=headers,
                json_body=patch_body,
            )
            return {"status": "updated", "entity_id": entity_id}
        if resp.status_code >= 400:
            self._raise_mapped_error(profile, resp)
        return {"status": "created", "entity_id": entity_id}

    async def patch_entity(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        entity_id: str,
        attributes: dict[str, Any],
        tenant: str | None,
    ) -> dict[str, Any]:
        headers = self._build_write_headers(
            profile,
            credentials,
            tenant=tenant,
            has_inline_context="@context" in attributes,
        )
        await self._request(
            profile,
            "PATCH",
            f"/ngsi-ld/v1/entities/{path_segment(entity_id)}/attrs",
            headers=headers,
            json_body=attributes,
        )
        return {"status": "patched", "entity_id": entity_id}

    async def delete_entity(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        entity_id: str,
        tenant: str | None,
    ) -> dict[str, Any]:
        headers = self._build_headers(profile, credentials, tenant=tenant)
        await self._request(
            profile,
            "DELETE",
            f"/ngsi-ld/v1/entities/{path_segment(entity_id)}",
            headers=headers,
        )
        return {"status": "deleted", "entity_id": entity_id}

    async def create_subscription(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        subscription: dict[str, Any],
        tenant: str | None,
    ) -> dict[str, Any]:
        notif = subscription.get("notification")
        if isinstance(notif, dict):
            endpoint = notif.get("endpoint")
            if isinstance(endpoint, dict) and isinstance(endpoint.get("uri"), str):
                assert_safe_public_url(endpoint["uri"], allow_http_local=self._allow_http_local)
        payload = {"type": "Subscription", **subscription}
        headers = self._build_write_headers(
            profile,
            credentials,
            tenant=tenant,
            has_inline_context="@context" in payload,
        )
        resp = await self._request(
            profile,
            "POST",
            "/ngsi-ld/v1/subscriptions",
            headers=headers,
            json_body=payload,
        )
        sub_id = subscription.get("id")
        if not sub_id:
            loc = resp.headers.get("Location", "")
            sub_id = loc.rstrip("/").rsplit("/", 1)[-1] if loc else None
        return {"status": "created", "subscription_id": sub_id}

    async def delete_subscription(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        subscription_id: str,
        tenant: str | None,
    ) -> dict[str, Any]:
        headers = self._build_headers(profile, credentials, tenant=tenant)
        await self._request(
            profile,
            "DELETE",
            f"/ngsi-ld/v1/subscriptions/{path_segment(subscription_id)}",
            headers=headers,
        )
        return {"status": "deleted", "subscription_id": subscription_id}

    @staticmethod
    def _enforce_byte_budget(
        items: list[dict[str, Any]], *, max_bytes: int
    ) -> tuple[list[dict[str, Any]], bool, str | None]:
        selected: list[dict[str, Any]] = []
        running_bytes = 2  # []
        for item in items:
            if not isinstance(item, dict):
                continue
            encoded_len = len(
                json.dumps(item, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            )
            if selected and (running_bytes + encoded_len + 1) > max_bytes:
                return selected, True, "max_response_bytes_exceeded"
            if not selected and encoded_len > max_bytes:
                raise DomainError(
                    code=ErrorCode.RESPONSE_TOO_LARGE,
                    message="Single entity exceeds max_response_bytes; narrow via pick/attrs.",
                    http_status=413,
                )
            selected.append(item)
            running_bytes += encoded_len + 1
        return selected, False, None
