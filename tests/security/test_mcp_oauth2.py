"""Security tests for MCP OAuth 2.1 Resource Server, JWKS validation, non-passthrough,
DNS rebinding protection, and installation/tenant isolation.
"""

from __future__ import annotations

import base64
import json
import time
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from contextbridge.adapters.inbound.http.api import create_http_router
from contextbridge.adapters.inbound.http.app import create_asgi_app
from contextbridge.adapters.inbound.http.session import InMemoryDashboardSessionManager
from contextbridge.adapters.inbound.http.webhooks import create_webhook_router
from contextbridge.adapters.inbound.mcp.auth import OAuth2ResourceTokenVerifier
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
    InstallationPermissions,
)
from contextbridge.infrastructure.logging import StructlogAuditAdapter


def _b64u_int(val: int) -> str:
    raw = val.to_bytes((val.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _generate_rsa_jwks() -> tuple[Any, dict[str, Any]]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = private_key.public_key().public_numbers()
    jwks = {
        "keys": [
            {
                "kty": "RSA",
                "use": "sig",
                "alg": "RS256",
                "kid": "test-rsa-1",
                "n": _b64u_int(pub.n),
                "e": _b64u_int(pub.e),
            }
        ]
    }
    return private_key, jwks


def _build_secured_test_app(
    monkeypatch: Any,
    *,
    observed_broker_auth_headers: list[str | None],
) -> tuple[Any, Any]:
    private_key, jwks = _generate_rsa_jwks()
    issuer = "https://auth.customer.eu/oidc"
    mcp_url = "http://127.0.0.1:8000/mcp"

    monkeypatch.setenv("TEST_BROKER_SERVICE_TOKEN", "broker-backend-only-secret")

    def broker_handler(request: httpx.Request) -> httpx.Response:
        observed_broker_auth_headers.append(request.headers.get("Authorization"))
        if request.url.path == "/ngsi-ld/v1/types":
            return httpx.Response(200, json={"typeList": [{"typeName": "WeatherObserved"}]})
        return httpx.Response(200, json=[])

    repo = InMemoryRepository()
    # Seed two installations to prove isolation
    repo.brokers[("inst-eu-1", "orion-eu-1")] = BrokerProfile(
        broker_id="orion-eu-1",
        installation_id="inst-eu-1",
        display_name="EU Orion 1",
        vendor=BrokerVendor.ORION_LD,
        base_url="https://orion.customer.eu",
        allowed_tenants=("berlin",),
        allowed_context_urls=(),
        auth_mode=BrokerAuthMode.STATIC_HEADER,
        secret_ref="bearer-env://TEST_BROKER_SERVICE_TOKEN",
        capabilities=BrokerCapabilities(
            spec_level="1.8",
            concise_option=CapabilitySupport.SUPPORTED,
            count_header=CapabilitySupport.SUPPORTED,
        ),
    )
    repo.brokers[("inst-other", "orion-other")] = BrokerProfile(
        broker_id="orion-other",
        installation_id="inst-other",
        display_name="Other Customer Orion",
        vendor=BrokerVendor.ORION_LD,
        base_url="https://orion.other.eu",
        allowed_tenants=("paris",),
        allowed_context_urls=(),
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
    verifier = OAuth2ResourceTokenVerifier(
        issuer=issuer,
        resource_audience=mcp_url,
        static_jwks=jwks,
        default_installation_id="inst-eu-1",
    )
    mcp_server = create_mcp_server(
        service=service,
        sdm_port=sdm,
        default_installation_id="inst-eu-1",
        allow_stdio_local=False,
        token_verifier=verifier,
        issuer_url=issuer,
        resource_server_url=mcp_url,
        required_scopes=["ngsi:read"],
    )
    app = create_asgi_app(
        mcp_server=mcp_server,
        http_router=create_http_router(
            service=service,
            repository=repo,
            secret_store=EnvSecretStoreAdapter(),
            adapters=adapters,
            session_manager=InMemoryDashboardSessionManager(session_secret="s" * 40),
            oidc_adapter=None,
            public_app_url="http://127.0.0.1:8000",
            mcp_public_url=mcp_url,
            allowed_origins=["http://127.0.0.1:*", "http://localhost:*"],
            default_installation_id="inst-eu-1",
            allow_local_http_brokers=False,
        ),
        webhook_router=create_webhook_router(
            repository=repo,
        ),
        allowed_hosts=["127.0.0.1:*", "localhost:*"],
        allowed_origins=["http://127.0.0.1:*", "http://localhost:*"],
    )
    return app, private_key


def _mint_jwt(
    private_key: Any,
    *,
    audience: str = "http://127.0.0.1:8000/mcp",
    issuer: str = "https://auth.customer.eu/oidc",
    scope: str = "ngsi:read sdm:read",
    installation_id: str = "inst-eu-1",
    tenants: list[str] | None = None,
    exp_offset: int = 300,
) -> str:
    now = int(time.time())
    payload: dict[str, Any] = {
        "sub": "mcp-user-42",
        "iss": issuer,
        "aud": audience,
        "iat": now,
        "exp": now + exp_offset,
        "scope": scope,
        "installation_id": installation_id,
        "tenants": tenants if tenants is not None else ["berlin"],
    }
    return jwt.encode(payload, private_key, algorithm="RS256", headers={"kid": "test-rsa-1"})


async def test_oauth2_bearer_enforcement_and_non_passthrough(monkeypatch: Any) -> None:
    observed_broker_headers: list[str | None] = []
    app, private_key = _build_secured_test_app(
        monkeypatch, observed_broker_auth_headers=observed_broker_headers
    )
    valid_token = _mint_jwt(private_key)
    wrong_aud_token = _mint_jwt(private_key, audience="https://wrong-resource.example")
    missing_scope_token = _mint_jwt(private_key, scope="openid profile")

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://127.0.0.1:8000"
        ) as client:
            # 1. Host & Origin DNS-rebinding guards
            bad_host = await client.post(
                "/mcp",
                headers={"Host": "evil.attacker.com", "Authorization": f"Bearer {valid_token}"},
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            )
            assert bad_host.status_code == 421

            bad_origin = await client.post(
                "/mcp",
                headers={
                    "Origin": "https://evil.attacker.com",
                    "Authorization": f"Bearer {valid_token}",
                },
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            )
            assert bad_origin.status_code == 403

            # 2. Missing bearer -> 401 with resource_metadata
            unauth = await client.post(
                "/mcp",
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            )
            assert unauth.status_code == 401
            assert "resource_metadata" in unauth.headers.get("www-authenticate", "")

            # 3. Wrong audience (RFC 8707 protection) -> 401
            wrong_aud = await client.post(
                "/mcp",
                headers={"Authorization": f"Bearer {wrong_aud_token}"},
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            )
            assert wrong_aud.status_code == 401

            # 4. Insufficient scope -> 403
            low_scope = await client.post(
                "/mcp",
                headers={"Authorization": f"Bearer {missing_scope_token}"},
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
            )
            assert low_scope.status_code == 403

        # 5. Valid OAuth2 JWT opens full MCP session, lists only inst-eu-1, NEVER forwards MCP JWT
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://127.0.0.1:8000",
            headers={"Authorization": f"Bearer {valid_token}"},
        ) as auth_client:
            async with streamable_http_client(
                "http://127.0.0.1:8000/mcp", http_client=auth_client
            ) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    res_brokers = await session.call_tool("list_brokers", {})
                    brokers_data = json.loads(res_brokers.content[0].text)
                    assert [b["broker_id"] for b in brokers_data["brokers"]] == ["orion-eu-1"]

                    # Cross-installation access attempt rejected cleanly
                    res_other = await session.call_tool(
                        "list_entity_types", {"broker_id": "orion-other"}
                    )
                    assert res_other.is_error is True
                    err_other = json.loads(res_other.content[0].text)
                    assert err_other["error"]["code"] == "BROKER_NOT_FOUND"

                    # Cross-tenant access attempt rejected cleanly
                    res_tenant = await session.call_tool(
                        "list_entity_types",
                        {"broker_id": "orion-eu-1", "tenant": "paris"},
                    )
                    assert res_tenant.is_error is True
                    err_tenant = json.loads(res_tenant.content[0].text)
                    assert err_tenant["error"]["code"] == "TENANT_ACCESS_DENIED"

                    # Authorized broker call uses backend secret, NEVER inbound MCP token
                    res_ok = await session.call_tool(
                        "list_entity_types",
                        {"broker_id": "orion-eu-1", "tenant": "berlin"},
                    )
                    assert res_ok.is_error is False
                    assert observed_broker_headers == ["Bearer broker-backend-only-secret"]
                    assert observed_broker_headers[0] != f"Bearer {valid_token}"


async def test_oauth2_verifier_fetches_and_caches_remote_jwks_via_httpx() -> None:
    private_key, jwks = _generate_rsa_jwks()
    jwks_fetches: list[str] = []

    def jwks_handler(request: httpx.Request) -> httpx.Response:
        jwks_fetches.append(request.headers.get("User-Agent", ""))
        return httpx.Response(200, json=jwks)

    verifier = OAuth2ResourceTokenVerifier(
        issuer="https://auth.sensifai.com/oidc",
        resource_audience="https://ngsi-mcp.sensifai.com/mcp",
        jwks_url="https://auth.sensifai.com/oidc/jwks",
        transport=httpx.MockTransport(jwks_handler),
    )
    token = jwt.encode(
        {
            "iss": "https://auth.sensifai.com/oidc",
            "aud": "https://ngsi-mcp.sensifai.com/mcp",
            "sub": "user-1",
            "scope": "ngsi:read",
            "exp": int(time.time()) + 300,
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "test-rsa-1"},
    )

    first = await verifier.verify_token(token)
    second = await verifier.verify_token(token)
    assert first is not None and second is not None
    assert first.subject == "user-1"
    # Second verification uses the cached JWKS key without hitting network again
    assert jwks_fetches == ["sensifai-ngsi-mcp/1.0"]


async def test_governed_writes_triple_lock_enforcement() -> None:
    private_key, jwks = _generate_rsa_jwks()
    written_calls: list[tuple[str, str]] = []

    def broker_handler(request: httpx.Request) -> httpx.Response:
        written_calls.append((request.method, request.url.path))
        if request.method == "POST" and request.url.path == "/ngsi-ld/v1/entities":
            return httpx.Response(201)
        if request.method == "POST" and request.url.path == "/ngsi-ld/v1/subscriptions":
            return httpx.Response(
                201, headers={"Location": "/ngsi-ld/v1/subscriptions/sub-created-1"}
            )
        if request.method == "DELETE":
            return httpx.Response(204)
        return httpx.Response(200, json={})

    repo = InMemoryRepository()
    adapters = {
        BrokerVendor.ORION_LD: OrionLdAdapter(transport=httpx.MockTransport(broker_handler))
    }
    sdm = OfflineSmartDataModelsAdapter()

    for bid, allow_broker_write in (("broker-ro", False), ("broker-rw", True)):
        await repo.upsert_broker(
            BrokerProfile(
                broker_id=bid,
                installation_id="inst-eu-1",
                display_name=bid,
                vendor=BrokerVendor.ORION_LD,
                base_url="https://orion.customer.eu",
                allowed_tenants=("berlin",),
                allowed_context_urls=(),
                allow_writes=allow_broker_write,
                allow_subscription_writes=allow_broker_write,
            )
        )

    service = ContextBridgeService(
        repository=repo,
        secret_store=EnvSecretStoreAdapter(),
        sdm_port=sdm,
        audit=StructlogAuditAdapter(),
        adapters=adapters,
    )
    verifier = OAuth2ResourceTokenVerifier(
        issuer="https://auth.customer.eu/oidc",
        resource_audience="http://127.0.0.1:8000/mcp",
        static_jwks=jwks,
        default_installation_id="inst-eu-1",
    )
    mcp_server = create_mcp_server(
        service=service,
        sdm_port=sdm,
        default_installation_id="inst-eu-1",
        allow_stdio_local=False,
        token_verifier=verifier,
        issuer_url="https://auth.customer.eu/oidc",
        resource_server_url="http://127.0.0.1:8000/mcp",
        required_scopes=["ngsi:read"],
    )
    app = create_asgi_app(
        mcp_server=mcp_server,
        http_router=create_http_router(
            service=service,
            repository=repo,
            secret_store=EnvSecretStoreAdapter(),
            adapters=adapters,
            session_manager=InMemoryDashboardSessionManager(session_secret="s" * 40),
            oidc_adapter=None,
            public_app_url="http://127.0.0.1:8000",
            mcp_public_url="http://127.0.0.1:8000/mcp",
            allowed_origins=["http://127.0.0.1:*", "http://localhost:*"],
            default_installation_id="inst-eu-1",
            allow_local_http_brokers=False,
        ),
        webhook_router=create_webhook_router(
            repository=repo,
        ),
        allowed_hosts=["127.0.0.1:*", "localhost:*"],
        allowed_origins=["http://127.0.0.1:*", "http://localhost:*"],
    )

    read_only_token = _mint_jwt(private_key, scope="ngsi:read sdm:read")
    rw_token = _mint_jwt(private_key, scope="ngsi:read sdm:read ngsi:write")
    sample_entity = {
        "id": "urn:ngsi-ld:WeatherObserved:W1",
        "type": "WeatherObserved",
        "temperature": {"type": "Property", "value": 21.5},
    }

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        # 0. By default (panel permissions disabled), write fails READ_ONLY_ENFORCED
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://127.0.0.1:8000",
            headers={"Authorization": f"Bearer {rw_token}"},
        ) as rw_client_init:
            async with streamable_http_client(
                "http://127.0.0.1:8000/mcp", http_client=rw_client_init
            ) as (r, w):
                async with ClientSession(r, w) as sess:
                    await sess.initialize()
                    res_default_ro = await sess.call_tool(
                        "upsert_entity",
                        {"broker_id": "broker-rw", "entity": sample_entity, "confirm": True},
                    )
                    assert res_default_ro.is_error is True
                    assert (
                        json.loads(res_default_ro.content[0].text)["error"]["code"]
                        == "READ_ONLY_ENFORCED"
                    )

        # Enable entity & subscription writes in the panel (no .env change!)
        await repo.update_installation_permissions(
            "inst-eu-1",
            InstallationPermissions(
                allow_entity_writes=True,
                allow_subscription_writes=True,
            ),
        )

        # 1. Read-only OAuth scope cannot mutate even when panel allows writes
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://127.0.0.1:8000",
            headers={"Authorization": f"Bearer {read_only_token}"},
        ) as ro_client:
            async with streamable_http_client(
                "http://127.0.0.1:8000/mcp", http_client=ro_client
            ) as (r, w):
                async with ClientSession(r, w) as sess:
                    await sess.initialize()
                    res = await sess.call_tool(
                        "upsert_entity",
                        {"broker_id": "broker-rw", "entity": sample_entity, "confirm": True},
                    )
                    assert res.is_error is True
                    assert json.loads(res.content[0].text)["error"]["code"] == "INSUFFICIENT_SCOPE"

        # 2. With ngsi:write: broker-ro fails READ_ONLY_ENFORCED,
        # confirm=False fails VALIDATION_FAILED, and confirm=True + broker-rw succeeds!
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://127.0.0.1:8000",
            headers={"Authorization": f"Bearer {rw_token}"},
        ) as rw_client:
            async with streamable_http_client(
                "http://127.0.0.1:8000/mcp", http_client=rw_client
            ) as (r, w):
                async with ClientSession(r, w) as sess:
                    await sess.initialize()
                    tools_list = {t.name: t for t in (await sess.list_tools()).tools}
                    assert tools_list["delete_entity"].annotations is not None
                    assert tools_list["delete_entity"].annotations.destructive_hint is True
                    assert tools_list["upsert_entity"].annotations is not None
                    assert tools_list["upsert_entity"].annotations.read_only_hint is False

                    res_ro_broker = await sess.call_tool(
                        "upsert_entity",
                        {"broker_id": "broker-ro", "entity": sample_entity, "confirm": True},
                    )
                    assert res_ro_broker.is_error is True
                    assert (
                        json.loads(res_ro_broker.content[0].text)["error"]["code"]
                        == "READ_ONLY_ENFORCED"
                    )

                    # Passing confirm=True without an operator-approved approval_id
                    # MUST NOT execute writes; it creates a pending approval & fails closed!
                    res_unconfirmed = await sess.call_tool(
                        "upsert_entity",
                        {"broker_id": "broker-rw", "entity": sample_entity, "confirm": True},
                    )
                    assert res_unconfirmed.is_error is True
                    unconf_err = json.loads(res_unconfirmed.content[0].text)["error"]
                    assert unconf_err["code"] == "APPROVAL_REQUIRED"
                    approval_upsert_id = unconf_err["details"]["approval_id"]

                    await repo.decide_write_approval(
                        "inst-eu-1",
                        approval_id=approval_upsert_id,
                        approver_subject="human-admin",
                        approve=True,
                    )

                    res_ok = await sess.call_tool(
                        "upsert_entity",
                        {
                            "broker_id": "broker-rw",
                            "entity": sample_entity,
                            "approval_id": approval_upsert_id,
                        },
                    )
                    assert res_ok.is_error is False, res_ok.content

                    sub_payload = {
                        "entities": [{"type": "WeatherObserved"}],
                        "notification": {
                            "endpoint": {
                                "uri": "https://ngsi-mcp.sensifai.com/webhooks/brokers/broker-rw"
                            }
                        },
                    }
                    res_sub_req = await sess.call_tool(
                        "create_subscription",
                        {"broker_id": "broker-rw", "subscription": sub_payload},
                    )
                    assert res_sub_req.is_error is True
                    sub_approval_id = json.loads(res_sub_req.content[0].text)["error"]["details"][
                        "approval_id"
                    ]
                    await repo.decide_write_approval(
                        "inst-eu-1",
                        approval_id=sub_approval_id,
                        approver_subject="human-admin",
                        approve=True,
                    )

                    res_sub = await sess.call_tool(
                        "create_subscription",
                        {
                            "broker_id": "broker-rw",
                            "subscription": sub_payload,
                            "approval_id": sub_approval_id,
                        },
                    )
                    assert res_sub.is_error is False, res_sub.content
                    assert json.loads(res_sub.content[0].text)["subscription_id"] == "sub-created-1"
                    assert ("POST", "/ngsi-ld/v1/entities") in written_calls
                    assert ("POST", "/ngsi-ld/v1/subscriptions") in written_calls
