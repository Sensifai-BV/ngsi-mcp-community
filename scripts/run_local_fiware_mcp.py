"""Local FIWARE (Orion-LD + Scorpio + Stellio) + PostgreSQL + MCP full-stack runner & verifier.

Usage:
  .venv/bin/python scripts/run_local_fiware_mcp.py --verify
  .venv/bin/python scripts/run_local_fiware_mcp.py --serve
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

import httpx
import jwt
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from contextbridge.adapters.inbound.http.api import create_http_router
from contextbridge.adapters.inbound.http.app import create_asgi_app
from contextbridge.adapters.inbound.http.session import DashboardSessionManager
from contextbridge.adapters.inbound.http.webhooks import create_webhook_router
from contextbridge.adapters.inbound.mcp import OAuth2ResourceTokenVerifier, create_mcp_server
from contextbridge.adapters.outbound.ngsi_ld import OrionLdAdapter, ScorpioAdapter, StellioAdapter
from contextbridge.adapters.outbound.postgres import PostgresRepository
from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter
from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
from contextbridge.application import ContextBridgeService
from contextbridge.domain import (
    BrokerAuthMode,
    BrokerProfile,
    BrokerVendor,
    Installation,
)
from contextbridge.infrastructure.logging import StructlogAuditAdapter

DEFAULT_PG_URL = (
    "postgresql+asyncpg://contextbridge:contextbridge_dev_pw@127.0.0.1:15432/contextbridge"
)
LOCAL_BROKERS = (
    ("local-orion-ld", "Local Orion-LD 1.13.0", BrokerVendor.ORION_LD, "http://127.0.0.1:11026"),
    ("local-scorpio", "Local Scorpio 6.0.2", BrokerVendor.SCORPIO, "http://127.0.0.1:19090"),
    ("local-stellio", "Local Stellio 2.39.1", BrokerVendor.STELLIO, "http://127.0.0.1:18083"),
)
ENTITY_ID = "urn:ngsi-ld:WeatherObserved:Preflight-Berlin-01"

RICH_ENTITY_PAYLOAD = {
    "id": ENTITY_ID,
    "type": "WeatherObserved",
    "scope": ["/EU/DE/Berlin"],
    "location": {
        "type": "GeoProperty",
        "value": {"type": "Point", "coordinates": [13.405, 52.52]},
    },
    "temperature": {
        "type": "Property",
        "value": 12.5,
        "unitCode": "CEL",
        "observedAt": "2026-11-30T09:00:00Z",
    },
    "name": {
        "type": "LanguageProperty",
        "languageMap": {"en": "Berlin Station", "de": "Messstation Berlin", "fr": "Station Berlin"},
    },
}

MINIMAL_ENTITY_PAYLOAD = {
    "id": ENTITY_ID,
    "type": "WeatherObserved",
    "location": RICH_ENTITY_PAYLOAD["location"],
    "temperature": RICH_ENTITY_PAYLOAD["temperature"],
}


def _b64u(val: int) -> str:
    return (
        base64.urlsafe_b64encode(val.to_bytes((val.bit_length() + 7) // 8, "big"))
        .rstrip(b"=")
        .decode("ascii")
    )


def _build_local_stack(
    *,
    db_url: str,
    host: str,
    port: int,
) -> tuple[Any, Any, PostgresRepository, ContextBridgeService, Any, str, str]:
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = priv.public_key().public_numbers()
    jwks = {
        "keys": [
            {
                "kty": "RSA",
                "use": "sig",
                "alg": "RS256",
                "kid": "local-dev-rsa-1",
                "n": _b64u(pub.n),
                "e": _b64u(pub.e),
            }
        ]
    }
    issuer = f"http://{host}:{port}/local-oidc"
    mcp_url = f"http://{host}:{port}/mcp"

    engine = create_async_engine(db_url, pool_size=5, connect_args={"timeout": 5})
    sf: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False)
    repo = PostgresRepository(sf)
    sdm = OfflineSmartDataModelsAdapter()
    secret_store = EnvSecretStoreAdapter()
    audit = StructlogAuditAdapter()
    adapters = {
        BrokerVendor.ORION_LD: OrionLdAdapter(allow_http_local=True),
        BrokerVendor.SCORPIO: ScorpioAdapter(allow_http_local=True),
        BrokerVendor.STELLIO: StellioAdapter(allow_http_local=True),
    }
    service = ContextBridgeService(
        repository=repo,
        secret_store=secret_store,
        sdm_port=sdm,
        audit=audit,
        adapters=adapters,
    )
    verifier = OAuth2ResourceTokenVerifier(
        issuer=issuer,
        resource_audience=mcp_url,
        static_jwks=jwks,
        default_installation_id="default",
    )
    mcp_server = create_mcp_server(
        service=service,
        sdm_port=sdm,
        default_installation_id="default",
        allow_stdio_local=False,
        token_verifier=verifier,
        issuer_url=issuer,
        resource_server_url=mcp_url,
        required_scopes=["ngsi:read"],
    )
    session_mgr = DashboardSessionManager(
        session_secret=secrets.token_urlsafe(36),
        session_factory=sf,
    )
    http_router = create_http_router(
        service=service,
        repository=repo,
        secret_store=secret_store,
        adapters=adapters,
        session_manager=session_mgr,
        oidc_adapter=None,
        public_app_url=f"http://{host}:{port}",
        mcp_public_url=mcp_url,
        allowed_origins=[f"http://{host}:{port}"],
        default_installation_id="default",
        allow_local_http_brokers=True,
    )
    webhook_router = create_webhook_router(
        repository=repo,
    )
    web_dist = Path(__file__).resolve().parents[1] / "web" / "dist"
    asgi_app = create_asgi_app(
        mcp_server=mcp_server,
        http_router=http_router,
        webhook_router=webhook_router,
        allowed_hosts=[f"{host}:{port}", f"localhost:{port}"],
        allowed_origins=[f"http://{host}:{port}", f"http://localhost:{port}"],
        web_dist_dir=str(web_dist) if web_dist.is_dir() else None,
    )
    token = jwt.encode(
        {
            "iss": issuer,
            "aud": mcp_url,
            "sub": "local-fiware-tester",
            "azp": "local-inspector",
            "scope": "ngsi:read sdm:read",
            "installation_id": "default",
            "iat": int(time.time()),
            "exp": int(time.time()) + 3600,
        },
        priv,
        algorithm="RS256",
        headers={"kid": "local-dev-rsa-1"},
    )
    return engine, asgi_app, repo, service, adapters, mcp_url, token


async def _seed_local_brokers(
    repo: PostgresRepository,
    adapters: dict[BrokerVendor, Any],
) -> None:
    await repo.ensure_installation(
        Installation(
            installation_id="default",
            display_name="Default Local FIWARE Installation",
            marketplace_enforced=False,
        )
    )
    secret_store = EnvSecretStoreAdapter()
    async with httpx.AsyncClient(timeout=10.0) as hc:
        for broker_id, display_name, vendor, base_url in LOCAL_BROKERS:
            entity_body = (
                MINIMAL_ENTITY_PAYLOAD if vendor == BrokerVendor.ORION_LD else RICH_ENTITY_PAYLOAD
            )
            seed_resp = await hc.post(
                f"{base_url}/ngsi-ld/v1/entities",
                json=entity_body,
                headers={"Content-Type": "application/json"},
            )
            if seed_resp.status_code not in (201, 204, 409):
                raise RuntimeError(
                    f"Failed seeding {broker_id} ({base_url}): "
                    f"{seed_resp.status_code} {seed_resp.text}"
                )
            if vendor == BrokerVendor.SCORPIO:
                await hc.post(
                    f"{base_url}/ngsi-ld/v1/temporal/entities",
                    json={
                        "id": ENTITY_ID,
                        "type": "WeatherObserved",
                        "scope": ["/EU/DE/Berlin"],
                        "temperature": [RICH_ENTITY_PAYLOAD["temperature"]],
                    },
                    headers={"Content-Type": "application/json"},
                )
            profile = BrokerProfile(
                broker_id=broker_id,
                installation_id="default",
                display_name=display_name,
                vendor=vendor,
                base_url=base_url,
                allowed_tenants=(),
                allowed_context_urls=(),
                auth_mode=BrokerAuthMode.NONE,
            )
            creds = await secret_store.resolve_broker_credentials(profile)
            caps, version = await adapters[vendor].probe_capabilities(profile, creds)
            await repo.upsert_broker(
                BrokerProfile(
                    broker_id=broker_id,
                    installation_id="default",
                    display_name=display_name,
                    vendor=vendor,
                    base_url=base_url,
                    allowed_tenants=(),
                    allowed_context_urls=(),
                    auth_mode=BrokerAuthMode.NONE,
                    version=version,
                    capabilities=caps,
                    last_probe_ok=True,
                )
            )


async def _run_verify(db_url: str, host: str, port: int) -> None:
    engine, asgi_app, repo, _, adapters, mcp_url, token = _build_local_stack(
        db_url=db_url, host=host, port=port
    )
    try:
        await _seed_local_brokers(repo, adapters)
        config = uvicorn.Config(asgi_app, host=host, port=port, log_level="warning")
        server = uvicorn.Server(config)
        serve_task = asyncio.create_task(server.serve())
        try:
            async with httpx.AsyncClient(timeout=5.0) as hc:
                for _ in range(50):
                    try:
                        r = await hc.get(f"http://{host}:{port}/healthz")
                        if r.status_code == 200:
                            break
                    except httpx.HTTPError:
                        pass
                    await asyncio.sleep(0.1)
                else:
                    raise RuntimeError("Local MCP server failed to pass /healthz")

                for asset in ("/logo.svg", "/cover.svg"):
                    resp = await hc.get(f"http://{host}:{port}{asset}")
                    assert resp.status_code == 200, f"{asset} returned {resp.status_code}"

            async with httpx.AsyncClient(
                timeout=15.0,
                headers={"Authorization": f"Bearer {token}"},
            ) as auth_client:
                async with streamable_http_client(mcp_url, http_client=auth_client) as (
                    read_stream,
                    write_stream,
                ):
                    async with ClientSession(read_stream, write_stream) as session:
                        init = await session.initialize()
                        print(f"MCP initialized: {init.server_info.name}")

                        tools = {t.name for t in (await session.list_tools()).tools}
                        assert len(tools) == 36, f"Unexpected tools: {tools}"

                        brokers_res = await session.call_tool("list_brokers", {})
                        assert brokers_res.is_error is False
                        brokers_json = json.loads(brokers_res.content[0].text)
                        found_ids = {b["broker_id"] for b in brokers_json["brokers"]}
                        for expected_id, _, _, _ in LOCAL_BROKERS:
                            assert expected_id in found_ids, f"Missing {expected_id}"
                        print(f"list_brokers verified: {sorted(found_ids)}")

                        for broker_id, _, vendor, _ in LOCAL_BROKERS:
                            cap_res = await session.call_tool(
                                "get_broker_capabilities", {"broker_id": broker_id}
                            )
                            assert cap_res.is_error is False

                            types_res = await session.call_tool(
                                "list_entity_types", {"broker_id": broker_id}
                            )
                            assert types_res.is_error is False
                            assert "WeatherObserved" in types_res.content[0].text

                            tinfo_res = await session.call_tool(
                                "get_entity_type_info",
                                {"broker_id": broker_id, "type_name": "WeatherObserved"},
                            )
                            assert tinfo_res.is_error is False
                            tinfo_json = json.loads(tinfo_res.content[0].text)
                            assert "smartDataModel" in tinfo_json["type_info"]

                            attrs_res = await session.call_tool(
                                "list_entity_attributes", {"broker_id": broker_id}
                            )
                            assert attrs_res.is_error is False
                            assert "temperature" in attrs_res.content[0].text

                            ent_res = await session.call_tool(
                                "get_entity",
                                {"broker_id": broker_id, "entity_id": ENTITY_ID},
                            )
                            assert ent_res.is_error is False
                            assert ENTITY_ID in ent_res.content[0].text

                            q_res = await session.call_tool(
                                "query_entities",
                                {
                                    "broker_id": broker_id,
                                    "entity_type": "WeatherObserved",
                                    "georel": "near;maxDistance==2000",
                                    "geometry": "Point",
                                    "coordinates": "[13.405, 52.52]",
                                },
                            )
                            assert q_res.is_error is False, q_res.content[0].text
                            q_json = json.loads(q_res.content[0].text)
                            assert q_json["returned_count"] >= 1, (
                                f"{broker_id} geo query returned 0"
                            )

                            sq_res = await session.call_tool(
                                "query_entities",
                                {
                                    "broker_id": broker_id,
                                    "entity_type": "WeatherObserved",
                                    "scope_q": "/EU/DE/#",
                                },
                            )
                            if vendor == BrokerVendor.ORION_LD:
                                assert sq_res.is_error is True
                                err = json.loads(sq_res.content[0].text)["error"]
                                assert err["code"] == "CAPABILITY_UNSUPPORTED"
                            else:
                                assert sq_res.is_error is False

                            tmp_res = await session.call_tool(
                                "query_temporal_entities",
                                {
                                    "broker_id": broker_id,
                                    "entity_id": ENTITY_ID,
                                    "timerel": "after",
                                    "time_at": "2025-01-01T00:00:00Z",
                                    "aggr_methods": ["avg"],
                                    "aggr_period_duration": "PT1H",
                                },
                            )
                            if vendor == BrokerVendor.ORION_LD:
                                assert tmp_res.is_error is True
                                assert (
                                    json.loads(tmp_res.content[0].text)["error"]["code"]
                                    == "CAPABILITY_UNSUPPORTED"
                                )
                            else:
                                assert tmp_res.is_error is False, tmp_res.content[0].text

                            sub_res = await session.call_tool(
                                "list_subscriptions",
                                {"broker_id": broker_id},
                            )
                            if vendor == BrokerVendor.STELLIO:
                                assert sub_res.is_error is True
                                assert (
                                    json.loads(sub_res.content[0].text)["error"]["code"]
                                    == "CAPABILITY_UNSUPPORTED"
                                )
                            else:
                                assert sub_res.is_error is False, sub_res.content[0].text

                            ev_res = await session.call_tool(
                                "get_recent_broker_events",
                                {"broker_id": broker_id},
                            )
                            assert ev_res.is_error is False, ev_res.content[0].text

                            print(
                                "All 11 read-only MCP tools verified live against "
                                f"{broker_id} ({vendor})"
                            )

                        sdm_res = await session.read_resource("sdm://models/WeatherObserved")
                        assert "WeatherObserved" in sdm_res.contents[0].text
                        print("Resource sdm://models/WeatherObserved verified.")

            usage_sum = await repo.get_usage_summary(subject_id="local-fiware-tester")
            assert usage_sum["total_quantity"] >= 18, f"Expected usage rows: {usage_sum}"
            audits = await repo.list_audit_events("default", limit=25)
            assert len(audits) >= 18
            print(
                "PostgreSQL persistence verified: "
                f"usage_outbox={usage_sum}, recent_audits={len(audits)}"
            )
        finally:
            server.should_exit = True
            with contextlib.suppress(Exception):
                await serve_task
    finally:
        await engine.dispose()


async def _run_serve(db_url: str, host: str, port: int) -> None:
    engine, asgi_app, repo, _, adapters, mcp_url, token = _build_local_stack(
        db_url=db_url, host=host, port=port
    )
    try:
        await _seed_local_brokers(repo, adapters)
        print(f"UI URL:  http://{host}:{port}")
        print(f"MCP URL: {mcp_url}")
        print(f"Bearer:  {token}")
        config = uvicorn.Config(asgi_app, host=host, port=port, log_level="info")
        await uvicorn.Server(config).serve()
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Local FIWARE + PostgreSQL + MCP runner")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--verify", action="store_true", help="Run full live E2E verification")
    group.add_argument("--serve", action="store_true", help="Run interactive local HTTP MCP server")
    parser.add_argument("--db-url", default=os.environ.get("DATABASE_URL", DEFAULT_PG_URL))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18000)
    args = parser.parse_args()

    if args.serve:
        asyncio.run(_run_serve(args.db_url, args.host, args.port))
    else:
        asyncio.run(_run_verify(args.db_url, args.host, args.port))


if __name__ == "__main__":
    main()
