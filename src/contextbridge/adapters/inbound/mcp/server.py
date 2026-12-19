"""MCP Python SDK v2 (MCPServer) inbound adapter exposing P0 read-only tools & resources."""

from __future__ import annotations

import json
from dataclasses import asdict
from typing import Annotated, Any

from pydantic import AnyHttpUrl, Field

from contextbridge.adapters.inbound.mcp.auth import principal_from_access_token
from contextbridge.application import ContextBridgeService
from contextbridge.domain import (
    SCOPE_NGSI_WRITE,
    AggregationMethod,
    BrokerVendor,
    DomainError,
    EntityPatchCommand,
    EntityQuery,
    EntityResultPage,
    EntityWriteCommand,
    ErrorCode,
    Principal,
    ProjectionFormat,
    SubscriptionCreateCommand,
    TemporalEntityQuery,
    TemporalRelation,
    validate_lon_lat_pair,
)
from contextbridge.ports import SmartDataModelsPort
from mcp.server import MCPServer
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver import Context
from mcp.server.subscriptions import SubscriptionBus
from mcp.types import CallToolResult, TextContent, ToolAnnotations

READ_ONLY_ANNOTATIONS = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)

WRITE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=False,
)

DESTRUCTIVE_WRITE_ANNOTATIONS = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=False,
    open_world_hint=False,
)


def _error_result(
    code: ErrorCode, message: str, *, details: dict[str, Any] | None = None
) -> CallToolResult:
    payload: dict[str, Any] = {"error": {"code": code.value, "message": message}}
    if details:
        payload["error"]["details"] = details
    return CallToolResult(
        is_error=True,
        content=[TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))],
        structured_content=payload,
    )


def _ok_result(data: dict[str, Any]) -> CallToolResult:
    return CallToolResult(
        is_error=False,
        content=[TextContent(type="text", text=json.dumps(data, ensure_ascii=False))],
        structured_content=data,
    )


def _resolve_principal(
    ctx: Context[Any, Any],
    *,
    default_installation_id: str,
    allow_stdio_local: bool,
) -> tuple[Principal, str | None, bool]:
    token_obj: AccessToken | None = None
    requested_workspace: str | None = None
    try:
        req_ctx = ctx.request_context
    except ValueError:
        req_ctx = None
    request = getattr(req_ctx, "request", None) if req_ctx else None
    if request is not None:
        headers = getattr(request, "headers", None)
        if headers is not None:
            requested_workspace = headers.get("x-contextbridge-workspace")
        scope = getattr(request, "scope", None)
        if isinstance(scope, dict) and "user" in scope:
            access_token = getattr(request.user, "access_token", None)
            if isinstance(access_token, AccessToken):
                token_obj = access_token

    principal = principal_from_access_token(
        token_obj,
        default_installation_id=default_installation_id,
        allow_stdio_local=allow_stdio_local,
    )
    if principal is None:
        raise DomainError(
            code=ErrorCode.UNAUTHENTICATED,
            message="Authenticated MCP principal is required.",
            http_status=401,
        )
    has_claim_ws = bool(
        token_obj is not None
        and token_obj.claims
        and (token_obj.claims.get("installation_id") or token_obj.claims.get("workspace_id"))
    )
    return principal, requested_workspace, has_claim_ws


def _safe_request_id(ctx: Context[Any, Any]) -> str | None:
    try:
        return str(ctx.request_id)
    except ValueError:
        return None


GeoCoordinatesArg = str | list[float | list[float] | list[list[float]] | list[list[list[float]]]]


def _parse_geo_coordinates(
    georel: str | None,
    geometry: str | None,
    coordinates: GeoCoordinatesArg | None,
) -> str | None:
    if any((georel, geometry, coordinates)) and not all((georel, geometry, coordinates)):
        raise DomainError(
            code=ErrorCode.VALIDATION_FAILED,
            message="georel, geometry, and coordinates must all be supplied together.",
            http_status=400,
        )
    if coordinates is None:
        return None
    if isinstance(coordinates, list):
        coords_parsed: Any = coordinates
        coords_str = json.dumps(coordinates, separators=(",", ":"))
    else:
        coords_str = coordinates
        try:
            coords_parsed = json.loads(coordinates)
        except (json.JSONDecodeError, TypeError) as exc:
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message="coordinates must be a valid GeoJSON JSON array.",
                http_status=400,
            ) from exc
    if len(coords_str) > 512:
        raise DomainError(
            code=ErrorCode.VALIDATION_FAILED,
            message="coordinates exceeds maximum length of 512 characters.",
            http_status=400,
        )
    if not isinstance(coords_parsed, list):
        raise DomainError(
            code=ErrorCode.VALIDATION_FAILED,
            message="coordinates must be a GeoJSON coordinate array.",
            http_status=400,
        )
    if len(coords_parsed) == 2 and all(
        isinstance(v, (int, float)) and not isinstance(v, bool) for v in coords_parsed
    ):
        validate_lon_lat_pair(float(coords_parsed[0]), float(coords_parsed[1]))
    return coords_str


def _page_payload(broker_id: str, items_key: str, page: EntityResultPage) -> dict[str, Any]:
    return {
        "broker_id": broker_id,
        items_key: list(page.entities),
        "returned_count": page.returned_count,
        "total_count": page.total_count,
        "offset": page.offset,
        "limit": page.limit,
        "has_more": page.has_more,
        "truncated": page.truncated,
        "truncation_reason": page.truncation_reason,
    }


def create_mcp_server(
    *,
    service: ContextBridgeService,
    sdm_port: SmartDataModelsPort,
    default_installation_id: str = "default",
    allow_stdio_local: bool = False,
    token_verifier: TokenVerifier | None = None,
    issuer_url: str | None = None,
    resource_server_url: str | None = None,
    required_scopes: list[str] | None = None,
    subscription_bus: SubscriptionBus | None = None,
) -> MCPServer:
    """Create the official MCP SDK v2 server with panel-controlled runtime permissions."""
    auth_settings: AuthSettings | None = None
    if token_verifier is not None and issuer_url and resource_server_url:
        auth_settings = AuthSettings(
            issuer_url=AnyHttpUrl(issuer_url),
            resource_server_url=AnyHttpUrl(resource_server_url),
            required_scopes=required_scopes or ["ngsi:read"],
            validate_token_resource=True,
        )

    instructions = (
        "Sensifai NGSI MCP bridge for Orion-LD, Stellio, Scorpio, and Orion NGSI-v2 Brokers. "
        "Tool permissions (reads, writes, deletes, subscriptions) are controlled dynamically in "
        "the installation and broker dashboard panel."
    )

    mcp = MCPServer(
        name="contextbridge-mcp",
        title="Sensifai NGSI MCP",
        version="0.1.0",
        instructions=instructions,
        token_verifier=token_verifier,
        auth=auth_settings,
        subscriptions=subscription_bus,
    )

    async def _resolve_principal_async(
        ctx: Context[Any, Any],
        *,
        default_installation_id: str,
        allow_stdio_local: bool,
    ) -> Principal:
        base_principal, req_ws, has_claim_ws = _resolve_principal(
            ctx,
            default_installation_id=default_installation_id,
            allow_stdio_local=allow_stdio_local,
        )
        return await service.resolve_mcp_principal(
            base_principal,
            requested_workspace=req_ws,
            has_explicit_jwt_workspace=has_claim_ws,
        )

    @mcp.tool(
        name="list_brokers",
        description="List configured NGSI-LD Context Broker profiles for the caller installation.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def list_brokers(ctx: Context[Any, Any]) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            brokers = await service.list_brokers(
                principal=principal,
                request_id=str(ctx.request_id),
            )
            return _ok_result(
                {
                    "brokers": [
                        {
                            "broker_id": b.broker_id,
                            "display_name": b.display_name,
                            "vendor": b.vendor.value,
                            "enabled": b.enabled,
                            "version": b.version,
                            "allowed_tenants": list(b.allowed_tenants),
                            "last_probe_ok": b.last_probe_ok,
                        }
                        for b in brokers
                    ]
                }
            )
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="get_broker_capabilities",
        description="Return verified NGSI-LD capabilities for a configured broker.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def get_broker_capabilities(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        refresh: Annotated[bool, Field(description="Probe the broker live if true.")] = False,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            broker, caps = await service.get_broker_capabilities(
                principal=principal,
                broker_id=broker_id,
                refresh=refresh,
                request_id=str(ctx.request_id),
            )
            return _ok_result(
                {
                    "broker_id": broker.broker_id,
                    "vendor": broker.vendor.value,
                    "version": broker.version,
                    "capabilities": {
                        "spec_level": caps.spec_level,
                        "concise_option": caps.concise_option.value,
                        "key_values_option": caps.key_values_option.value,
                        "pick_omit": caps.pick_omit.value,
                        "geo_queries": caps.geo_queries.value,
                        "scope_q": caps.scope_q.value,
                        "language_property": caps.language_property.value,
                        "json_property": caps.json_property.value,
                        "temporal_api": caps.temporal_api.value,
                        "list_attributes": caps.list_attributes.value,
                        "count_header": caps.count_header.value,
                        "source_identity": caps.source_identity.value,
                        "max_limit": caps.max_limit,
                    },
                }
            )
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="list_entity_types",
        description=(
            "List NGSI-LD entity types registered in a broker, optionally filtered by keyword."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def list_entity_types(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
        keyword: Annotated[str | None, Field(max_length=128)] = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 50,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            items = await service.list_entity_types(
                principal=principal,
                broker_id=broker_id,
                tenant=tenant,
                keyword=keyword,
                limit=limit,
                request_id=str(ctx.request_id),
            )
            return _ok_result({"broker_id": broker_id, "types": items, "count": len(items)})
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="get_entity_type_info",
        description=(
            "Get attribute details and Smart Data Model grounding for an NGSI-LD entity type."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def get_entity_type_info(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        type_name: Annotated[str, Field(min_length=1, max_length=256)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            info = await service.get_entity_type_info(
                principal=principal,
                broker_id=broker_id,
                type_name=type_name,
                tenant=tenant,
                request_id=str(ctx.request_id),
            )
            return _ok_result({"broker_id": broker_id, "type_info": info})
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="list_entity_attributes",
        description="List NGSI-LD attributes present in a broker, optionally filtered by keyword.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def list_entity_attributes(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
        keyword: Annotated[str | None, Field(max_length=128)] = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 50,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            attrs = await service.list_entity_attributes(
                principal=principal,
                broker_id=broker_id,
                tenant=tenant,
                keyword=keyword,
                limit=limit,
                request_id=str(ctx.request_id),
            )
            return _ok_result({"broker_id": broker_id, "attributes": attrs, "count": len(attrs)})
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="get_entity",
        description="Retrieve a single NGSI-LD entity by ID with bounded attribute projection.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def get_entity(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        entity_id: Annotated[str, Field(min_length=1, max_length=512)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
        pick: Annotated[list[str] | None, Field(max_length=50)] = None,
        omit: Annotated[list[str] | None, Field(max_length=50)] = None,
        projection: ProjectionFormat = ProjectionFormat.CONCISE,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            entity = await service.get_entity(
                principal=principal,
                broker_id=broker_id,
                entity_id=entity_id,
                tenant=tenant,
                pick=tuple(pick or ()),
                omit=tuple(omit or ()),
                projection=projection.value,
                request_id=str(ctx.request_id),
            )
            return _ok_result({"broker_id": broker_id, "entity": entity})
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="query_entities",
        description=(
            "Query NGSI-LD entities with bounded pagination, projection, geo, and scopeQ filters."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def query_entities(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
        entity_type: Annotated[str | None, Field(max_length=256)] = None,
        id_pattern: Annotated[str | None, Field(max_length=256)] = None,
        q: Annotated[str | None, Field(max_length=512)] = None,
        scope_q: Annotated[str | None, Field(max_length=256)] = None,
        georel: Annotated[str | None, Field(max_length=128)] = None,
        geometry: Annotated[str | None, Field(max_length=64)] = None,
        coordinates: Annotated[
            GeoCoordinatesArg | None,
            Field(description="GeoJSON coordinate array or JSON-encoded array string."),
        ] = None,
        pick: Annotated[list[str] | None, Field(max_length=50)] = None,
        omit: Annotated[list[str] | None, Field(max_length=50)] = None,
        projection: ProjectionFormat = ProjectionFormat.CONCISE,
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            coords_str = _parse_geo_coordinates(georel, geometry, coordinates)

            query = EntityQuery(
                broker_id=broker_id,
                tenant=tenant,
                entity_type=entity_type,
                id_pattern=id_pattern,
                q=q,
                scope_q=scope_q,
                georel=georel,
                geometry=geometry,
                coordinates=coords_str,
                pick=tuple(pick or ()),
                omit=tuple(omit or ()),
                projection=projection,
                limit=limit,
                offset=offset,
            )
            page = await service.query_entities(
                principal=principal,
                query=query,
                request_id=str(ctx.request_id),
            )
            return _ok_result(_page_payload(broker_id, "entities", page))
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="query_temporal_entities",
        description=(
            "Query historical NGSI-LD Temporal API records or time-bucketed aggregations "
            "(read-only) for brokers with temporal_api support (e.g. Scorpio and Stellio)."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def query_temporal_entities(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
        entity_id: Annotated[str | None, Field(max_length=512)] = None,
        entity_type: Annotated[str | None, Field(max_length=256)] = None,
        id_pattern: Annotated[str | None, Field(max_length=256)] = None,
        attrs: Annotated[list[str] | None, Field(max_length=50)] = None,
        q: Annotated[str | None, Field(max_length=512)] = None,
        scope_q: Annotated[str | None, Field(max_length=256)] = None,
        georel: Annotated[str | None, Field(max_length=128)] = None,
        geometry: Annotated[str | None, Field(max_length=64)] = None,
        coordinates: Annotated[
            GeoCoordinatesArg | None,
            Field(description="GeoJSON coordinate array or JSON-encoded array string."),
        ] = None,
        timerel: TemporalRelation | None = None,
        time_at: Annotated[str | None, Field(max_length=64)] = None,
        end_time_at: Annotated[str | None, Field(max_length=64)] = None,
        timeproperty: Annotated[str | None, Field(max_length=64)] = None,
        last_n: Annotated[int | None, Field(ge=1, le=1000)] = None,
        aggr_methods: Annotated[list[AggregationMethod] | None, Field(max_length=8)] = None,
        aggr_period_duration: Annotated[str | None, Field(max_length=64)] = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            coords_str = _parse_geo_coordinates(georel, geometry, coordinates)
            tquery = TemporalEntityQuery(
                broker_id=broker_id,
                tenant=tenant,
                entity_id=entity_id,
                entity_type=entity_type,
                id_pattern=id_pattern,
                attrs=tuple(attrs or ()),
                q=q,
                scope_q=scope_q,
                georel=georel,
                geometry=geometry,
                coordinates=coords_str,
                timerel=timerel,
                time_at=time_at,
                end_time_at=end_time_at,
                timeproperty=timeproperty,
                last_n=last_n,
                aggr_methods=tuple(aggr_methods or ()),
                aggr_period_duration=aggr_period_duration,
                limit=limit,
                offset=offset,
            )
            page = await service.query_temporal_entities(
                principal=principal,
                query=tquery,
                request_id=str(ctx.request_id),
            )
            return _ok_result(_page_payload(broker_id, "entities", page))
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="list_subscriptions",
        description=(
            "List configured NGSI-LD subscriptions on a broker (read-only) with sensitive "
            "webhook auth headers redacted."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def list_subscriptions(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            page = await service.list_subscriptions(
                principal=principal,
                broker_id=broker_id,
                tenant=tenant,
                limit=limit,
                offset=offset,
                request_id=str(ctx.request_id),
            )
            return _ok_result(_page_payload(broker_id, "subscriptions", page))
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="get_subscription",
        description=(
            "Retrieve a single NGSI-LD subscription definition by ID (read-only) with "
            "sensitive endpoint tokens redacted."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def get_subscription(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        subscription_id: Annotated[str, Field(min_length=1, max_length=512)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            subscription = await service.get_subscription(
                principal=principal,
                broker_id=broker_id,
                subscription_id=subscription_id,
                tenant=tenant,
                request_id=str(ctx.request_id),
            )
            return _ok_result({"broker_id": broker_id, "subscription": subscription})
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.resource(
        "sdm://models",
        name="smart_data_models_catalog",
        description="Bundled offline-safe Smart Data Models schema catalog.",
        mime_type="application/json",
    )
    def list_sdm_resource() -> str:
        return json.dumps({"models": sdm_port.list_bundled_models()}, ensure_ascii=False)

    @mcp.resource(
        "sdm://models/{model_name}",
        name="smart_data_model_detail",
        description="Bundled Smart Data Model reference metadata by model name.",
        mime_type="application/json",
    )
    def get_sdm_resource(model_name: str) -> str:
        model = sdm_port.get_bundled_model(model_name)
        if model is None:
            return json.dumps({"error": {"code": "NOT_FOUND", "model": model_name}})
        return json.dumps(model, ensure_ascii=False)

    @mcp.tool(
        name="get_recent_broker_events",
        description=(
            "Inspect recent pushed FIWARE broker subscription webhook notifications received "
            "by ContextBridge (read-only)."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def get_recent_broker_events(
        ctx: Context[Any, Any],
        broker_id: Annotated[str | None, Field(max_length=128)] = None,
        subscription_id: Annotated[str | None, Field(max_length=256)] = None,
        tenant: Annotated[str | None, Field(max_length=128)] = None,
        entity_id: Annotated[str | None, Field(max_length=512)] = None,
        entity_type: Annotated[str | None, Field(max_length=256)] = None,
        since: Annotated[str | None, Field(max_length=64)] = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 20,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            events = await service.list_broker_events(
                principal=principal,
                broker_id=broker_id,
                subscription_id=subscription_id,
                tenant=tenant,
                entity_id=entity_id,
                entity_type=entity_type,
                since=since,
                limit=limit,
                request_id=_safe_request_id(ctx),
            )
            client_protocol_version: str | None = None
            try:
                sess = getattr(ctx, "session", None)
                c_params = getattr(sess, "client_params", None) if sess else None
                if c_params is not None:
                    raw_proto = getattr(c_params, "protocolVersion", None)
                    client_protocol_version = str(raw_proto) if raw_proto is not None else None
            except ValueError:
                client_protocol_version = None

            resource_uri = f"events://brokers/{broker_id}" if broker_id else "events://brokers/all"
            delivery_mode = (
                "resource_subscribe_and_polling"
                if subscription_bus is not None
                else "polling_fallback"
            )
            return _ok_result(
                {
                    "broker_id": broker_id,
                    "delivery_mode": delivery_mode,
                    "subscription_resource_uri": resource_uri,
                    "client_protocol_version": client_protocol_version,
                    "events": [
                        {
                            "event_id": ev.event_id,
                            "broker_id": ev.broker_id,
                            "tenant": ev.tenant,
                            "subscription_id": ev.subscription_id,
                            "notified_at": ev.notified_at.isoformat(),
                            "received_at": ev.received_at.isoformat(),
                            "entity_ids": list(ev.entity_ids),
                            "entity_types": list(ev.entity_types),
                            "payload": ev.payload,
                        }
                        for ev in events
                    ],
                }
            )
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.resource(
        "events://brokers/{broker_id}",
        name="broker_notification_events",
        description=(
            "Live subscription notifications pushed by FIWARE brokers (use 'all' for any broker)."
        ),
        mime_type="application/json",
    )
    async def get_broker_events_resource(ctx: Context[Any, Any], broker_id: str) -> str:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            target_broker = None if broker_id == "all" else broker_id
            events = await service.list_broker_events(
                principal=principal,
                broker_id=target_broker,
                limit=20,
                request_id=str(ctx.request_id),
            )
            return json.dumps(
                {
                    "broker_id": broker_id,
                    "events": [
                        {
                            "event_id": ev.event_id,
                            "broker_id": ev.broker_id,
                            "subscription_id": ev.subscription_id,
                            "notified_at": ev.notified_at.isoformat(),
                            "entity_ids": list(ev.entity_ids),
                            "entity_types": list(ev.entity_types),
                            "payload": ev.payload,
                        }
                        for ev in events
                    ],
                },
                ensure_ascii=False,
            )
        except DomainError as exc:
            return json.dumps({"error": {"code": exc.code.value, "message": exc.message}})

    @mcp.tool(
        name="upsert_entity",
        description=(
            f"Create or update an entity on a write-enabled broker "
            f"(requires panel permission, per-broker allow_writes, "
            f"{SCOPE_NGSI_WRITE} when enabled, and an operator-approved approval_id)."
        ),
        annotations=WRITE_ANNOTATIONS,
    )
    async def upsert_entity(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        entity: Annotated[dict[str, Any], Field(description="Entity JSON with id and type.")],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
        context_urls: Annotated[list[str] | None, Field(max_length=20)] = None,
        confirm: Annotated[
            bool,
            Field(description="Deprecated boolean hint; never authorizes writes alone."),
        ] = False,
        approval_id: Annotated[
            str | None,
            Field(
                max_length=128,
                description="Single-use human operator approval_id from admin console.",
            ),
        ] = None,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            cmd = EntityWriteCommand(
                broker_id=broker_id,
                entity=entity,
                tenant=tenant,
                context_urls=tuple(context_urls or ()),
                confirm=confirm,
                approval_id=approval_id,
            )
            res = await service.upsert_entity(
                principal=principal,
                command=cmd,
                request_id=str(ctx.request_id),
            )
            return _ok_result({"broker_id": broker_id, **res})
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="patch_entity",
        description=(
            "Partially update attributes on an existing entity "
            "(panel-controlled + operator-approved approval_id required)."
        ),
        annotations=WRITE_ANNOTATIONS,
    )
    async def patch_entity(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        entity_id: Annotated[str, Field(min_length=1, max_length=512)],
        attributes: Annotated[dict[str, Any], Field(description="Attributes payload to patch.")],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
        context_urls: Annotated[list[str] | None, Field(max_length=20)] = None,
        confirm: Annotated[bool, Field()] = False,
        approval_id: Annotated[str | None, Field(max_length=128)] = None,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            cmd = EntityPatchCommand(
                broker_id=broker_id,
                entity_id=entity_id,
                attributes=attributes,
                tenant=tenant,
                context_urls=tuple(context_urls or ()),
                confirm=confirm,
                approval_id=approval_id,
            )
            res = await service.patch_entity(
                principal=principal,
                command=cmd,
                request_id=str(ctx.request_id),
            )
            return _ok_result({"broker_id": broker_id, **res})
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="delete_entity",
        description=(
            "Delete an entity from a delete-enabled broker (DESTRUCTIVE: "
            "controlled by panel permissions + operator-approved approval_id)."
        ),
        annotations=DESTRUCTIVE_WRITE_ANNOTATIONS,
    )
    async def delete_entity(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        entity_id: Annotated[str, Field(min_length=1, max_length=512)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
        confirm: Annotated[bool, Field()] = False,
        approval_id: Annotated[str | None, Field(max_length=128)] = None,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            res = await service.delete_entity(
                principal=principal,
                broker_id=broker_id,
                entity_id=entity_id,
                tenant=tenant,
                confirm=confirm,
                approval_id=approval_id,
                request_id=str(ctx.request_id),
            )
            return _ok_result({"broker_id": broker_id, **res})
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="create_subscription",
        description=(
            "Create an NGSI subscription on a subscription-write-enabled broker "
            "(controlled by panel permissions + operator-approved approval_id)."
        ),
        annotations=WRITE_ANNOTATIONS,
    )
    async def create_subscription(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        subscription: Annotated[dict[str, Any], Field(description="Subscription payload.")],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
        context_urls: Annotated[list[str] | None, Field(max_length=20)] = None,
        confirm: Annotated[bool, Field()] = False,
        approval_id: Annotated[str | None, Field(max_length=128)] = None,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            cmd = SubscriptionCreateCommand(
                broker_id=broker_id,
                subscription=subscription,
                tenant=tenant,
                context_urls=tuple(context_urls or ()),
                confirm=confirm,
                approval_id=approval_id,
            )
            res = await service.create_subscription(
                principal=principal,
                command=cmd,
                request_id=str(ctx.request_id),
            )
            return _ok_result({"broker_id": broker_id, **res})
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="delete_subscription",
        description=(
            "Delete a subscription from a subscription-write-enabled broker (DESTRUCTIVE: "
            "controlled by panel permissions + operator-approved approval_id)."
        ),
        annotations=DESTRUCTIVE_WRITE_ANNOTATIONS,
    )
    async def delete_subscription(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        subscription_id: Annotated[str, Field(min_length=1, max_length=512)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
        confirm: Annotated[bool, Field()] = False,
        approval_id: Annotated[str | None, Field(max_length=128)] = None,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            res = await service.delete_subscription(
                principal=principal,
                broker_id=broker_id,
                subscription_id=subscription_id,
                tenant=tenant,
                confirm=confirm,
                approval_id=approval_id,
                request_id=str(ctx.request_id),
            )
            return _ok_result({"broker_id": broker_id, **res})
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="list_iot_agents",
        description="List configured FIWARE IoT Agents registered for this installation.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def list_iot_agents(ctx: Context[Any, Any]) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            agents = await service.list_iot_agents(
                principal=principal,
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(
                {
                    "iot_agents": [
                        {
                            "agent_id": a.agent_id,
                            "display_name": a.display_name,
                            "protocol": a.protocol.value,
                            "broker_id": a.broker_id,
                            "allowed_tenants": list(a.allowed_tenants),
                            "enabled": a.enabled,
                            "version": a.version,
                            "last_probe_ok": a.last_probe_ok,
                        }
                        for a in agents
                    ]
                }
            )
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="get_iot_agent",
        description="Get profile and configuration metadata for a single FIWARE IoT Agent.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def get_iot_agent(
        ctx: Context[Any, Any],
        agent_id: Annotated[str, Field(min_length=1, max_length=128)],
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            a = await service.get_iot_agent(
                principal=principal,
                agent_id=agent_id,
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(
                {
                    "agent_id": a.agent_id,
                    "display_name": a.display_name,
                    "protocol": a.protocol.value,
                    "base_url": a.base_url,
                    "broker_id": a.broker_id,
                    "allowed_tenants": list(a.allowed_tenants),
                    "enabled": a.enabled,
                    "version": a.version,
                    "capabilities": {
                        k: (v.value if hasattr(v, "value") else v)
                        for k, v in asdict(a.capabilities).items()
                    },
                    "last_probed_at": a.last_probed_at.isoformat() if a.last_probed_at else None,
                    "last_probe_ok": a.last_probe_ok,
                }
            )
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="get_iot_agent_health",
        description="Probe live northbound health (/iot/about) of a configured FIWARE IoT Agent.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def get_iot_agent_health(
        ctx: Context[Any, Any],
        agent_id: Annotated[str, Field(min_length=1, max_length=128)],
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            saved, about = await service.probe_iot_agent(
                principal=principal,
                agent_id=agent_id,
                action="get_iot_agent_health",
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(
                {
                    "agent_id": saved.agent_id,
                    "probe_ok": saved.last_probe_ok,
                    "version": saved.version,
                    "about": about,
                }
            )
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="get_iot_agent_capabilities",
        description="Probe and return measured northbound API capabilities of a FIWARE IoT Agent.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def get_iot_agent_capabilities(
        ctx: Context[Any, Any],
        agent_id: Annotated[str, Field(min_length=1, max_length=128)],
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            saved, _ = await service.probe_iot_agent(
                principal=principal,
                agent_id=agent_id,
                action="get_iot_agent_capabilities",
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(
                {
                    "agent_id": saved.agent_id,
                    "protocol": saved.protocol.value,
                    "version": saved.version,
                    "capabilities": {
                        k: (v.value if hasattr(v, "value") else v)
                        for k, v in asdict(saved.capabilities).items()
                    },
                }
            )
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="list_registered_devices",
        description="List devices registered in a FIWARE IoT Agent (secrets/apikeys redacted).",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def list_registered_devices(
        ctx: Context[Any, Any],
        agent_id: Annotated[str, Field(min_length=1, max_length=128)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 50,
        offset: Annotated[int, Field(ge=0)] = 0,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            devices = await service.list_registered_devices(
                principal=principal,
                agent_id=agent_id,
                tenant=tenant,
                limit=limit,
                offset=offset,
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(
                {
                    "agent_id": agent_id,
                    "count": len(devices),
                    "devices": [asdict(d) for d in devices],
                }
            )
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="get_device_details",
        description="Inspect full normalized registration details of a device in an IoT Agent.",
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def get_device_details(
        ctx: Context[Any, Any],
        agent_id: Annotated[str, Field(min_length=1, max_length=128)],
        device_id: Annotated[str, Field(min_length=1, max_length=256)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            device = await service.get_device_details(
                principal=principal,
                agent_id=agent_id,
                device_id=device_id,
                tenant=tenant,
                request_id=_safe_request_id(ctx),
            )
            return _ok_result({"agent_id": agent_id, "device": asdict(device)})
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="get_device_registration",
        description=(
            "Retrieve provisioning metadata (protocol, transport, entity target) for a device."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def get_device_registration(
        ctx: Context[Any, Any],
        agent_id: Annotated[str, Field(min_length=1, max_length=128)],
        device_id: Annotated[str, Field(min_length=1, max_length=256)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            device = await service.get_device_details(
                principal=principal,
                agent_id=agent_id,
                device_id=device_id,
                tenant=tenant,
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(
                {
                    "agent_id": agent_id,
                    "device_id": device.device_id,
                    "entity_name": device.entity_name,
                    "entity_type": device.entity_type,
                    "protocol": device.protocol,
                    "transport": device.transport,
                    "timezone": device.timezone,
                    "explicit_attrs": device.explicit_attrs,
                    "ngsi_version": device.ngsi_version,
                }
            )
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="get_device_entity_mapping",
        description=(
            "Resolve the link between a registered IoT device, stored asset mappings, "
            "and its live Context Broker twin entity."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def get_device_entity_mapping(
        ctx: Context[Any, Any],
        agent_id: Annotated[str, Field(min_length=1, max_length=128)],
        device_id: Annotated[str, Field(min_length=1, max_length=256)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            mapping = await service.get_device_entity_mapping(
                principal=principal,
                agent_id=agent_id,
                device_id=device_id,
                tenant=tenant,
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(mapping)
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="list_device_attributes",
        description=(
            "List active, lazy, command, and static attributes configured on an IoT device "
            "vs attributes observed in the broker."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def list_device_attributes(
        ctx: Context[Any, Any],
        agent_id: Annotated[str, Field(min_length=1, max_length=128)],
        device_id: Annotated[str, Field(min_length=1, max_length=256)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            attrs = await service.list_device_attributes(
                principal=principal,
                agent_id=agent_id,
                device_id=device_id,
                tenant=tenant,
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(attrs)
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="diagnose_device",
        description=(
            "Run non-destructive ingestion diagnostics for an IoT device, separating directly "
            "observed evidence from inferred root-cause hints."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def diagnose_device(
        ctx: Context[Any, Any],
        agent_id: Annotated[str, Field(min_length=1, max_length=128)],
        device_id: Annotated[str, Field(min_length=1, max_length=256)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
        stale_threshold_seconds: Annotated[int, Field(ge=60, le=604800)] = 3600,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            report = await service.diagnose_device(
                principal=principal,
                agent_id=agent_id,
                device_id=device_id,
                tenant=tenant,
                stale_threshold_seconds=stale_threshold_seconds,
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(report)
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="list_device_mappings",
        description=(
            "List explicit multi-device-to-asset Digital Twin mappings filtered by "
            "agent, asset_id, or entity_id."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def list_device_mappings(
        ctx: Context[Any, Any],
        agent_id: Annotated[str | None, Field(max_length=128)] = None,
        asset_id: Annotated[str | None, Field(max_length=256)] = None,
        entity_id: Annotated[str | None, Field(max_length=512)] = None,
        limit: Annotated[int, Field(ge=1, le=200)] = 100,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            items = await service.list_device_mappings(
                principal=principal,
                agent_id=agent_id,
                asset_id=asset_id,
                entity_id=entity_id,
                limit=limit,
                request_id=_safe_request_id(ctx),
            )
            return _ok_result({"count": len(items), "mappings": [asdict(m) for m in items]})
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="plan_query",
        description=(
            "Build a deterministic, capability-checked execution plan across NGSI-LD, NGSI-v2, "
            "Temporal, QuantumLeap, and linked IoT Agents without executing mutations."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def plan_query(
        ctx: Context[Any, Any],
        operation: Annotated[str, Field(pattern=r"^(entity|temporal)$")] = "entity",
        broker_ids: Annotated[list[str] | None, Field(max_length=10)] = None,
        entity_type: Annotated[str | None, Field(max_length=256)] = None,
        entity_id: Annotated[str | None, Field(max_length=512)] = None,
        id_pattern: Annotated[str | None, Field(max_length=256)] = None,
        q: Annotated[str | None, Field(max_length=500)] = None,
        georel: Annotated[str | None, Field(max_length=100)] = None,
        geometry: Annotated[str | None, Field(max_length=64)] = None,
        coordinates: Annotated[GeoCoordinatesArg | None, Field()] = None,
        scope_q: Annotated[str | None, Field(max_length=256)] = None,
        pick: Annotated[list[str] | None, Field(max_length=50)] = None,
        omit: Annotated[list[str] | None, Field(max_length=50)] = None,
        projection: ProjectionFormat = ProjectionFormat.KEY_VALUES,
        tenant: Annotated[str | None, Field(max_length=128)] = None,
        timerel: TemporalRelation = TemporalRelation.AFTER,
        time_at: Annotated[str | None, Field(max_length=64)] = None,
        end_time_at: Annotated[str | None, Field(max_length=64)] = None,
        aggr_methods: Annotated[list[AggregationMethod] | None, Field(max_length=8)] = None,
        aggr_period_duration: Annotated[str | None, Field(max_length=32)] = None,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            coords_str = _parse_geo_coordinates(georel, geometry, coordinates)
            plan = await service.plan_unified_query(
                principal=principal,
                operation=operation,
                broker_ids=tuple(broker_ids or ()),
                entity_type=entity_type,
                entity_id=entity_id,
                id_pattern=id_pattern,
                q=q,
                georel=georel,
                geometry=geometry,
                coordinates=coords_str,
                scope_q=scope_q,
                pick=tuple(pick or ()),
                omit=tuple(omit or ()),
                projection=projection,
                tenant=tenant,
                timerel=timerel,
                time_at=time_at,
                end_time_at=end_time_at,
                aggr_methods=tuple(aggr_methods or ()),
                aggr_period_duration=aggr_period_duration,
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(plan)
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="get_query_cache_stats",
        description=(
            "Inspect installation-scoped bounded query cache hit/miss, eviction, and "
            "invalidation diagnostics."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def get_query_cache_stats(ctx: Context[Any, Any]) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            stats = await service.get_query_cache_stats(
                principal=principal,
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(stats)
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="traverse_relationship_graph",
        description=(
            "Perform bounded Digital Twin graph traversal starting from an entity with cycle "
            "detection, optional reverse lookups, hierarchy classification, and provenance."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def traverse_relationship_graph(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        root_entity_id: Annotated[str, Field(min_length=1, max_length=512)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
        max_depth: Annotated[int, Field(ge=1, le=4)] = 2,
        max_nodes: Annotated[int, Field(ge=1, le=50)] = 25,
        relationship_filter: Annotated[list[str] | None, Field(max_length=20)] = None,
        include_reverse: Annotated[bool, Field()] = False,
        reverse_relationships: Annotated[list[str] | None, Field(max_length=10)] = None,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            res = await service.traverse_relationship_graph(
                principal=principal,
                broker_id=broker_id,
                root_entity_id=root_entity_id,
                tenant=tenant,
                max_depth=max_depth,
                max_nodes=max_nodes,
                relationship_filter=tuple(relationship_filter or ()),
                include_reverse=include_reverse,
                reverse_relationships=tuple(reverse_relationships or ()),
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(res)
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="get_asset_hierarchy",
        description=(
            "Resolve Site -> Building -> Line -> Machine -> Asset -> Device hierarchies "
            "combining Digital Twin relationships and stored IoT device mappings."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def get_asset_hierarchy(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        root_entity_id: Annotated[str, Field(min_length=1, max_length=512)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
        max_depth: Annotated[int, Field(ge=1, le=4)] = 3,
        max_nodes: Annotated[int, Field(ge=1, le=50)] = 40,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            res = await service.get_asset_hierarchy(
                principal=principal,
                broker_id=broker_id,
                root_entity_id=root_entity_id,
                tenant=tenant,
                max_depth=max_depth,
                max_nodes=max_nodes,
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(res)
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="validate_sdm_entity",
        description=(
            "Validate an NGSI-LD entity JSON payload and its @context IRIs against bundled "
            "offline Smart Data Models schemas."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def validate_sdm_entity(
        ctx: Context[Any, Any],
        entity: Annotated[dict[str, Any], Field()],
        model_name: Annotated[str | None, Field(max_length=128)] = None,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            res = await service.validate_sdm_entity(
                principal=principal,
                entity=entity,
                model_name=model_name,
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(res)
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="assist_semantic_query",
        description=(
            "Deterministically compile structured attribute filters (eq/ne/gt/gte/lt/lte/match) "
            "into valid NGSI-LD/NGSI-v2 q syntax with Smart Data Model attribute checks."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def assist_semantic_query(
        ctx: Context[Any, Any],
        clauses: Annotated[list[dict[str, Any]], Field(min_length=1, max_length=10)],
        model_name: Annotated[str | None, Field(max_length=128)] = None,
        vendor: BrokerVendor = BrokerVendor.ORION_LD,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            res = await service.assist_semantic_query(
                principal=principal,
                clauses=clauses,
                model_name=model_name,
                vendor=vendor,
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(res)
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="normalize_entity_provenance",
        description=(
            "Return normalized, strictly non-fabricated data provenance (broker, vendor, tenant, "
            "observedAt/modifiedAt, linked IoT devices) for an entity."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def normalize_entity_provenance(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        entity_id: Annotated[str, Field(min_length=1, max_length=512)],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            res = await service.normalize_entity_provenance(
                principal=principal,
                broker_id=broker_id,
                entity_id=entity_id,
                tenant=tenant,
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(res)
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="preview_change_plan",
        description=(
            "Dry-run preview before broker writes: inspects live target entity state, computes "
            "payload SHA-256, attribute diff, and deterministic rollback compensation plan."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def preview_change_plan(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        operation_type: Annotated[str, Field(pattern=r"^(upsert_entity|patch_entity)$")],
        target_id: Annotated[str, Field(min_length=1, max_length=512)],
        proposed_payload: Annotated[dict[str, Any], Field()],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            res = await service.preview_change_plan(
                principal=principal,
                broker_id=broker_id,
                operation_type=operation_type,
                target_id=target_id,
                proposed_payload=proposed_payload,
                tenant=tenant,
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(res)
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    @mcp.tool(
        name="verify_change_outcome",
        description=(
            "Verify post-write live Context Broker entity state matches expected attribute values."
        ),
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def verify_change_outcome(
        ctx: Context[Any, Any],
        broker_id: Annotated[str, Field(min_length=1, max_length=128)],
        entity_id: Annotated[str, Field(min_length=1, max_length=512)],
        expected_attributes: Annotated[dict[str, Any], Field()],
        tenant: Annotated[str | None, Field(max_length=128)] = None,
    ) -> CallToolResult:
        try:
            principal = await _resolve_principal_async(
                ctx,
                default_installation_id=default_installation_id,
                allow_stdio_local=allow_stdio_local,
            )
            res = await service.verify_change_outcome(
                principal=principal,
                broker_id=broker_id,
                entity_id=entity_id,
                expected_attributes=expected_attributes,
                tenant=tenant,
                request_id=_safe_request_id(ctx),
            )
            return _ok_result(res)
        except DomainError as exc:
            return _error_result(exc.code, exc.message, details=exc.details)

    return mcp
