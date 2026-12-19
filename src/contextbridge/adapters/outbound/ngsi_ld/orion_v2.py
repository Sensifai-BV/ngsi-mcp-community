"""Legacy FIWARE Orion NGSI-v2 + QuantumLeap adapter implementing BrokerPort."""

from __future__ import annotations

import json
from typing import Any

import httpx

from contextbridge.adapters.outbound.ngsi_ld.base import (
    BaseNgsiLdAdapter,
    _sanitize_subscription_dict,
    path_segment,
)
from contextbridge.adapters.outbound.safe_transport import outbound_transport
from contextbridge.adapters.outbound.smart_data_models import assert_safe_public_url
from contextbridge.domain import (
    DEFAULT_MAX_RESPONSE_BYTES,
    BrokerCapabilities,
    BrokerProfile,
    BrokerVendor,
    CapabilitySupport,
    DomainError,
    EntityQuery,
    EntityResultPage,
    ErrorCode,
    ProjectionFormat,
    TemporalEntityQuery,
    TemporalRelation,
)
from contextbridge.ports import BrokerCredentials

_QL_PERIOD_MAP: dict[str, str] = {
    "PT1S": "second",
    "PT1M": "minute",
    "PT1H": "hour",
    "P1D": "day",
}

_QL_METHOD_MAP: dict[str, str] = {
    "avg": "avg",
    "sum": "sum",
    "min": "min",
    "max": "max",
    "totalCount": "count",
}


def _geojson_to_v2_coords(raw_coords: str) -> str:
    """Convert GeoJSON [lon, lat] (or nested ring) into Orion NGSI-v2 ``lat,lon;...``."""
    try:
        parsed = json.loads(raw_coords)
    except (json.JSONDecodeError, TypeError):
        return raw_coords

    def _pair_to_lat_lon(pair: Any) -> str:
        if isinstance(pair, list) and len(pair) >= 2:
            return f"{pair[1]},{pair[0]}"
        raise DomainError(
            code=ErrorCode.VALIDATION_FAILED,
            message="Invalid coordinates array for NGSI-v2 geo query.",
            http_status=400,
        )

    if isinstance(parsed, list) and parsed:
        if isinstance(parsed[0], (int, float)):
            return _pair_to_lat_lon(parsed)
        if isinstance(parsed[0], list):
            ring = parsed[0] if isinstance(parsed[0][0], list) else parsed
            return ";".join(_pair_to_lat_lon(pt) for pt in ring)
    raise DomainError(
        code=ErrorCode.VALIDATION_FAILED,
        message="coordinates must be a non-empty GeoJSON array.",
        http_status=400,
    )


class OrionV2Adapter(BaseNgsiLdAdapter):
    """FIWARE Orion NGSI-v2 + optional QuantumLeap time-series adapter."""

    vendor = BrokerVendor.ORION_V2

    def _build_v2_headers(
        self,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        json_content_type: bool = False,
    ) -> dict[str, str]:
        headers: dict[str, str] = {"Accept": "application/json", **credentials.headers}
        if tenant:
            headers["Fiware-Service"] = tenant
        if json_content_type:
            headers["Content-Type"] = "application/json"
        return headers

    async def probe_capabilities(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
    ) -> tuple[BrokerCapabilities, str | None]:
        headers = self._build_v2_headers(credentials, tenant=None)
        version: str | None = None
        try:
            ver_resp = await self._request(profile, "GET", "/version", headers=headers)
            ver_json = ver_resp.json()
            if isinstance(ver_json, dict) and isinstance(ver_json.get("orion"), dict):
                raw_ver = ver_json["orion"].get("version")
                if raw_ver:
                    version = str(raw_ver)
        except DomainError as exc:
            if exc.code == ErrorCode.BROKER_UNAVAILABLE:
                raise
            version = None

        subs_sup = CapabilitySupport.UNSUPPORTED
        try:
            await self._request(
                profile,
                "GET",
                "/v2/subscriptions",
                headers=headers,
                params={"limit": "1"},
            )
            subs_sup = CapabilitySupport.SUPPORTED
        except DomainError as exc:
            if exc.code == ErrorCode.BROKER_UNAVAILABLE:
                raise

        temporal_sup = CapabilitySupport.UNSUPPORTED
        if profile.temporal_base_url:
            assert_safe_public_url(
                profile.temporal_base_url, allow_http_local=self._allow_http_local
            )
            try:
                async with httpx.AsyncClient(
                    timeout=self._timeout,
                    follow_redirects=False,
                    transport=outbound_transport(
                        self._transport, allow_http_local=self._allow_http_local
                    ),
                ) as client:
                    ql_resp = await client.get(
                        f"{profile.temporal_base_url.rstrip('/')}/v2/version",
                        headers=headers,
                    )
                if ql_resp.status_code < 400:
                    temporal_sup = CapabilitySupport.SUPPORTED
            except httpx.HTTPError:
                temporal_sup = CapabilitySupport.UNSUPPORTED

        caps = BrokerCapabilities(
            spec_level="NGSI-v2",
            concise_option=CapabilitySupport.UNSUPPORTED,
            key_values_option=CapabilitySupport.SUPPORTED,
            pick_omit=CapabilitySupport.PARTIAL,
            geo_queries=CapabilitySupport.SUPPORTED,
            scope_q=CapabilitySupport.UNSUPPORTED,
            language_property=CapabilitySupport.UNSUPPORTED,
            json_property=CapabilitySupport.PARTIAL,
            temporal_api=temporal_sup,
            subscriptions_api=subs_sup,
            list_attributes=CapabilitySupport.SUPPORTED,
            count_header=CapabilitySupport.SUPPORTED,
            source_identity=CapabilitySupport.SUPPORTED if version else CapabilitySupport.PARTIAL,
            max_limit=100,
        )
        return caps, version

    async def list_types(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        keyword: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        headers = self._build_v2_headers(credentials, tenant=tenant)
        resp = await self._request(
            profile,
            "GET",
            "/v2/types",
            headers=headers,
            params={"limit": str(limit)},
        )
        raw = resp.json()
        if not isinstance(raw, list):
            return []
        kw = keyword.lower().strip() if keyword else None
        out: list[dict[str, Any]] = []
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            type_name = str(entry.get("type", ""))
            if kw and kw not in type_name.lower():
                continue
            raw_attrs = entry.get("attrs")
            attrs_dict: dict[str, Any] = raw_attrs if isinstance(raw_attrs, dict) else {}
            out.append(
                {
                    "id": type_name,
                    "typeName": type_name,
                    "attributeNames": sorted(str(k) for k in attrs_dict),
                    "entityCount": entry.get("count"),
                }
            )
            if len(out) >= limit:
                break
        return out

    async def get_type_info(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        type_name: str,
        tenant: str | None,
    ) -> dict[str, Any]:
        headers = self._build_v2_headers(credentials, tenant=tenant)
        resp = await self._request(
            profile, "GET", f"/v2/types/{path_segment(type_name)}", headers=headers
        )
        raw = resp.json()
        if not isinstance(raw, dict):
            raise DomainError(
                code=ErrorCode.UPSTREAM_ERROR,
                message="Unexpected non-object type metadata response from Orion v2.",
                http_status=502,
            )
        return {"typeName": type_name, **raw}

    async def list_attributes(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        keyword: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        types_list = await self.list_types(
            profile, credentials, tenant=tenant, keyword=None, limit=100
        )
        kw = keyword.lower().strip() if keyword else None
        seen: set[str] = set()
        attrs: list[dict[str, Any]] = []
        for t in types_list:
            for attr_name in t.get("attributeNames", ()):
                if attr_name in seen:
                    continue
                if kw and kw not in attr_name.lower():
                    continue
                seen.add(attr_name)
                attrs.append({"id": attr_name, "attributeName": attr_name})
                if len(attrs) >= limit:
                    return attrs
        return attrs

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
        if projection == ProjectionFormat.KEY_VALUES.value:
            params["options"] = "keyValues"
        if pick:
            params["attrs"] = ",".join(pick)
        headers = self._build_v2_headers(credentials, tenant=tenant)
        resp = await self._request(
            profile,
            "GET",
            f"/v2/entities/{path_segment(entity_id)}",
            headers=headers,
            params=params or None,
        )
        raw = resp.json()
        if not isinstance(raw, dict):
            raise DomainError(
                code=ErrorCode.UPSTREAM_ERROR,
                message="Unexpected non-object entity response from Orion v2.",
                http_status=502,
            )
        if omit:
            for k in omit:
                if k not in ("id", "type"):
                    raw.pop(k, None)
        encoded_len = len(
            json.dumps(raw, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        )
        if encoded_len > DEFAULT_MAX_RESPONSE_BYTES:
            raise DomainError(
                code=ErrorCode.RESPONSE_TOO_LARGE,
                message="Entity payload exceeds max_response_bytes; use pick/attrs.",
                http_status=413,
            )
        return raw

    async def query_entities(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        query: EntityQuery,
        effective_tenant: str | None,
    ) -> EntityResultPage:
        if query.scope_q:
            raise DomainError(
                code=ErrorCode.CAPABILITY_UNSUPPORTED,
                message="Orion NGSI-v2 does not support NGSI-LD scopeQ filtering.",
                http_status=400,
            )
        params: dict[str, str] = {
            "limit": str(query.limit),
            "offset": str(query.offset),
        }
        options: list[str] = []
        if query.include_count:
            options.append("count")
        if query.projection == ProjectionFormat.KEY_VALUES:
            options.append("keyValues")
        if options:
            params["options"] = ",".join(options)
        if query.id_pattern:
            params["idPattern"] = query.id_pattern
        if query.entity_type:
            params["type"] = query.entity_type
        if query.pick:
            params["attrs"] = ",".join(query.pick)
        if query.q:
            params["q"] = query.q
        if query.georel and query.geometry and query.coordinates:
            params["georel"] = query.georel.replace("==", ":")
            params["geometry"] = query.geometry.lower()
            params["coords"] = _geojson_to_v2_coords(query.coordinates)

        headers = self._build_v2_headers(credentials, tenant=effective_tenant)
        resp = await self._request(profile, "GET", "/v2/entities", headers=headers, params=params)
        raw = resp.json()
        entities = [e for e in raw if isinstance(e, dict)] if isinstance(raw, list) else []
        if query.omit:
            for e in entities:
                for k in query.omit:
                    if k not in ("id", "type"):
                        e.pop(k, None)

        total_count: int | None = None
        count_hdr = resp.headers.get("Fiware-Total-Count")
        if count_hdr is not None and count_hdr.isdigit():
            total_count = int(count_hdr)

        bounded, truncated, reason = self._enforce_byte_budget(
            entities, max_bytes=query.max_response_bytes
        )
        has_more = (total_count is not None and (query.offset + len(bounded)) < total_count) or len(
            entities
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
        if not profile.temporal_base_url:
            raise DomainError(
                code=ErrorCode.CAPABILITY_UNSUPPORTED,
                message=(
                    f"Broker '{profile.broker_id}' has no temporal_base_url "
                    "(QuantumLeap) configured."
                ),
                http_status=400,
            )
        assert_safe_public_url(profile.temporal_base_url, allow_http_local=self._allow_http_local)
        params: dict[str, str] = {"limit": str(query.limit), "offset": str(query.offset)}
        if query.entity_type:
            params["type"] = query.entity_type
        if query.attrs:
            params["attrs"] = ",".join(query.attrs)
        if query.last_n is not None:
            params["lastN"] = str(query.last_n)
        if query.timerel == TemporalRelation.AFTER and query.time_at:
            params["fromDate"] = query.time_at
        elif query.timerel == TemporalRelation.BEFORE and query.time_at:
            params["toDate"] = query.time_at
        elif query.timerel == TemporalRelation.BETWEEN and query.time_at and query.end_time_at:
            params["fromDate"] = query.time_at
            params["toDate"] = query.end_time_at

        if query.aggr_methods:
            mapped_method = _QL_METHOD_MAP.get(query.aggr_methods[0].value)
            if mapped_method is None:
                raise DomainError(
                    code=ErrorCode.CAPABILITY_UNSUPPORTED,
                    message=(
                        f"QuantumLeap does not support aggregation '{query.aggr_methods[0].value}'."
                    ),
                    http_status=400,
                )
            params["aggrMethod"] = mapped_method
        if query.aggr_period_duration:
            mapped_period = _QL_PERIOD_MAP.get(query.aggr_period_duration.strip())
            if mapped_period is None:
                raise DomainError(
                    code=ErrorCode.CAPABILITY_UNSUPPORTED,
                    message=(
                        "QuantumLeap only supports PT1S, PT1M, PT1H, or P1D aggr_period_duration."
                    ),
                    http_status=400,
                )
            params["aggrPeriod"] = mapped_period

        ql_base = profile.temporal_base_url.rstrip("/")
        ql_path = (
            f"/v2/entities/{path_segment(query.entity_id)}" if query.entity_id else "/v2/entities"
        )
        headers = self._build_v2_headers(credentials, tenant=effective_tenant)
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout,
                follow_redirects=False,
                transport=outbound_transport(
                    self._transport, allow_http_local=self._allow_http_local
                ),
            ) as client:
                resp = await client.get(f"{ql_base}{ql_path}", headers=headers, params=params)
        except httpx.HTTPError as exc:
            raise DomainError(
                code=ErrorCode.BROKER_UNAVAILABLE,
                message=f"QuantumLeap for '{profile.broker_id}' connection failed.",
                retryable=True,
                http_status=503,
            ) from exc
        if resp.status_code >= 400:
            self._raise_mapped_error(profile, resp)
        raw = resp.json()
        items = (
            [raw]
            if isinstance(raw, dict)
            else [e for e in raw if isinstance(e, dict)]
            if isinstance(raw, list)
            else []
        )
        bounded, truncated, reason = self._enforce_byte_budget(
            items, max_bytes=query.max_response_bytes
        )
        return EntityResultPage(
            entities=tuple(bounded),
            returned_count=len(bounded),
            total_count=None,
            offset=query.offset,
            limit=query.limit,
            has_more=len(items) >= query.limit,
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
        headers = self._build_v2_headers(credentials, tenant=tenant)
        resp = await self._request(
            profile,
            "GET",
            "/v2/subscriptions",
            headers=headers,
            params={"limit": str(limit), "offset": str(offset), "options": "count"},
        )
        raw = resp.json()
        items = (
            [_sanitize_subscription_dict(item) for item in raw if isinstance(item, dict)]
            if isinstance(raw, list)
            else []
        )
        count_hdr = resp.headers.get("Fiware-Total-Count")
        total_count = int(count_hdr) if (count_hdr is not None and count_hdr.isdigit()) else None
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
        headers = self._build_v2_headers(credentials, tenant=tenant)
        resp = await self._request(
            profile,
            "GET",
            f"/v2/subscriptions/{path_segment(subscription_id)}",
            headers=headers,
        )
        raw = resp.json()
        if not isinstance(raw, dict):
            raise DomainError(
                code=ErrorCode.UPSTREAM_ERROR,
                message="Unexpected non-object subscription response from Orion v2.",
                http_status=502,
            )
        sanitized: dict[str, Any] = _sanitize_subscription_dict(raw)
        return sanitized

    async def upsert_entity(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        entity: dict[str, Any],
        tenant: str | None,
    ) -> dict[str, Any]:
        payload = {k: v for k, v in entity.items() if k != "@context"}
        headers = self._build_v2_headers(credentials, tenant=tenant, json_content_type=True)
        await self._request(
            profile,
            "POST",
            "/v2/entities",
            headers=headers,
            params={"options": "upsert"},
            json_body=payload,
        )
        return {"status": "upserted", "entity_id": str(entity["id"])}

    async def patch_entity(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        entity_id: str,
        attributes: dict[str, Any],
        tenant: str | None,
    ) -> dict[str, Any]:
        payload = {k: v for k, v in attributes.items() if k != "@context"}
        headers = self._build_v2_headers(credentials, tenant=tenant, json_content_type=True)
        await self._request(
            profile,
            "PATCH",
            f"/v2/entities/{path_segment(entity_id)}/attrs",
            headers=headers,
            json_body=payload,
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
        headers = self._build_v2_headers(credentials, tenant=tenant)
        await self._request(
            profile,
            "DELETE",
            f"/v2/entities/{path_segment(entity_id)}",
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
            for key in ("http", "httpCustom"):
                target = notif.get(key)
                if isinstance(target, dict) and isinstance(target.get("url"), str):
                    assert_safe_public_url(target["url"], allow_http_local=self._allow_http_local)
        payload = {k: v for k, v in subscription.items() if k != "@context"}
        headers = self._build_v2_headers(credentials, tenant=tenant, json_content_type=True)
        resp = await self._request(
            profile,
            "POST",
            "/v2/subscriptions",
            headers=headers,
            json_body=payload,
        )
        loc = resp.headers.get("Location", "")
        sub_id = loc.rstrip("/").rsplit("/", 1)[-1] if loc else subscription.get("id")
        return {"status": "created", "subscription_id": sub_id}

    async def delete_subscription(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        subscription_id: str,
        tenant: str | None,
    ) -> dict[str, Any]:
        headers = self._build_v2_headers(credentials, tenant=tenant)
        await self._request(
            profile,
            "DELETE",
            f"/v2/subscriptions/{path_segment(subscription_id)}",
            headers=headers,
        )
        return {"status": "deleted", "subscription_id": subscription_id}
