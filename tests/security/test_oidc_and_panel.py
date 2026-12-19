"""Security tests for Logto OIDC PKCE S256, CSRF state, Gatekeeper client, and HMAC webhooks."""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from contextbridge.adapters.inbound.http.api import create_http_router
from contextbridge.adapters.inbound.http.app import create_asgi_app
from contextbridge.adapters.inbound.http.session import (
    SESSION_COOKIE_NAME,
    InMemoryDashboardSessionManager,
)
from contextbridge.adapters.inbound.http.webhooks import create_webhook_router
from contextbridge.adapters.inbound.mcp.server import create_mcp_server
from contextbridge.adapters.outbound.logto_oidc import (
    LogtoOidcAdapter,
    OidcMetadata,
    pkce_challenge_s256,
)
from contextbridge.adapters.outbound.postgres import InMemoryRepository
from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter
from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
from contextbridge.application import ContextBridgeService
from contextbridge.infrastructure.logging import StructlogAuditAdapter


def _sign_webhook(secret: str, ts: int, raw_body: bytes) -> str:
    mac = hmac.new(secret.encode("utf-8"), f"{ts}.".encode() + raw_body, hashlib.sha256).hexdigest()
    return f"t={ts},v1={mac}"


async def test_logto_oidc_pkce_s256_and_nonce_verification() -> None:
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = priv.public_key().public_numbers()

    def b64u(val: int) -> str:
        return (
            base64.urlsafe_b64encode(val.to_bytes((val.bit_length() + 7) // 8, "big"))
            .rstrip(b"=")
            .decode("ascii")
        )

    jwks_doc = {
        "keys": [
            {
                "kty": "RSA",
                "use": "sig",
                "alg": "RS256",
                "kid": "logto-k1",
                "n": b64u(pub.n),
                "e": b64u(pub.e),
            }
        ]
    }

    seen_token_form: dict[str, Any] = {}
    state_holder: dict[str, str] = {}

    seen_jwks_ua: list[str] = []

    def oidc_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oidc/jwks"):
            seen_jwks_ua.append(request.headers.get("User-Agent", ""))
            return httpx.Response(200, json=jwks_doc)
        if request.url.path.endswith("/oidc/token"):
            from urllib.parse import parse_qs

            seen_token_form.update(parse_qs(request.content.decode("utf-8")))
            id_token = jwt.encode(
                {
                    "sub": "logto-user-1",
                    "iss": "https://auth.sensifai.com/oidc",
                    "aud": "client-123",
                    "nonce": state_holder["nonce"],
                    "iat": int(time.time()),
                    "exp": int(time.time()) + 300,
                    "email": "operator@customer.eu",
                    "email_verified": True,
                    "name": "EU Operator",
                },
                priv,
                algorithm="RS256",
                headers={"kid": "logto-k1"},
            )
            return httpx.Response(200, json={"access_token": "at-xyz", "id_token": id_token})
        return httpx.Response(404)

    oidc = LogtoOidcAdapter(
        endpoint="https://auth.sensifai.com",
        client_id="client-123",
        client_secret="secret-xyz",
        transport=httpx.MockTransport(oidc_handler),
    )
    oidc._cached_meta = OidcMetadata(
        issuer="https://auth.sensifai.com/oidc",
        authorization_endpoint="https://auth.sensifai.com/oidc/auth",
        token_endpoint="https://auth.sensifai.com/oidc/token",
        userinfo_endpoint=None,
        jwks_uri="https://auth.sensifai.com/oidc/jwks",
        end_session_endpoint=None,
    )

    auth_url, attempt = await oidc.create_login_redirect(
        redirect_uri="https://mcp.customer.eu/api/v1/auth/callback"
    )
    assert pkce_challenge_s256(attempt.code_verifier) in auth_url
    assert "code_challenge_method=S256" in auth_url
    state_holder["nonce"] = attempt.nonce

    verified = await oidc.exchange_code(
        code="auth-code-1",
        attempt=attempt,
    )
    assert verified.subject == "logto-user-1"
    assert verified.email == "operator@customer.eu"
    assert seen_token_form["code_verifier"] == [attempt.code_verifier]
    assert seen_jwks_ua == ["sensifai-ngsi-mcp/1.0"]


async def test_public_branding_assets_served(tmp_path: Any) -> None:
    (tmp_path / "index.html").write_text("<html><body>Sensifai NGSI MCP</body></html>")
    (tmp_path / "logo.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'></svg>")
    (tmp_path / "cover.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'></svg>")

    repo = InMemoryRepository()
    sdm = OfflineSmartDataModelsAdapter()
    secret_store = EnvSecretStoreAdapter()
    service = ContextBridgeService(
        repository=repo,
        secret_store=secret_store,
        sdm_port=sdm,
        audit=StructlogAuditAdapter(),
        adapters={},
    )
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
            default_installation_id="default",
            allow_local_http_brokers=False,
        ),
        webhook_router=create_webhook_router(
            repository=repo,
        ),
        allowed_hosts=["ngsi-mcp.sensifai.com"],
        allowed_origins=["https://ngsi-mcp.sensifai.com"],
        web_dist_dir=str(tmp_path),
    )

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="https://ngsi-mcp.sensifai.com"
    ) as client:
        for asset in ("/logo.svg", "/cover.svg"):
            resp = await client.get(asset)
            assert resp.status_code == 200
            assert "image/svg+xml" in resp.headers["content-type"]
            assert "<svg" in resp.text


async def test_panel_permissions_endpoints_toggle_installation_and_broker_access() -> None:
    from contextbridge.domain import BrokerProfile, BrokerVendor

    repo = InMemoryRepository()
    sdm = OfflineSmartDataModelsAdapter()
    secret_store = EnvSecretStoreAdapter()
    service = ContextBridgeService(
        repository=repo,
        secret_store=secret_store,
        sdm_port=sdm,
        audit=StructlogAuditAdapter(),
        adapters={},
    )
    await repo.upsert_broker(
        BrokerProfile(
            broker_id="b-panel",
            installation_id="default",
            display_name="Panel Broker",
            vendor=BrokerVendor.ORION_LD,
            base_url="https://orion.customer.eu",
            allowed_tenants=(),
            allowed_context_urls=(),
        )
    )
    session_mgr = InMemoryDashboardSessionManager(session_secret="p" * 40)
    _, cookie_val = await session_mgr.create_session(
        issuer="https://auth.sensifai.com/oidc",
        subject="logto-user-1",
        installation_id="default",
    )
    # Dashboard requests re-read membership: the session user is an admin of the org.
    from contextbridge.domain import OrganizationMember, OrgRole

    await repo.upsert_organization_member(
        OrganizationMember(
            org_id="org-default",
            issuer="https://auth.sensifai.com/oidc",
            external_subject="logto-user-1",
            role=OrgRole.ADMIN,
            status="active",
        )
    )
    app = create_asgi_app(
        mcp_server=create_mcp_server(service=service, sdm_port=sdm, allow_stdio_local=True),
        http_router=create_http_router(
            service=service,
            repository=repo,
            secret_store=secret_store,
            adapters={},
            session_manager=session_mgr,
            oidc_adapter=None,
            public_app_url="https://ngsi-mcp.sensifai.com",
            mcp_public_url="https://ngsi-mcp.sensifai.com/mcp",
            allowed_origins=["https://ngsi-mcp.sensifai.com"],
            default_installation_id="default",
            allow_local_http_brokers=False,
        ),
        webhook_router=create_webhook_router(
            repository=repo,
        ),
        allowed_hosts=["ngsi-mcp.sensifai.com"],
        allowed_origins=["https://ngsi-mcp.sensifai.com"],
    )

    headers = {"Origin": "https://ngsi-mcp.sensifai.com"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="https://ngsi-mcp.sensifai.com",
    ) as anon_client:
        me_anon = await anon_client.get("/api/v1/auth/me")
        assert me_anon.status_code == 200
        anon_body = me_anon.json()
        assert anon_body["authenticated"] is False
        assert "read_only_mode" in anon_body
        assert "permissions" not in anon_body
        assert "writes_enabled" not in anon_body

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="https://ngsi-mcp.sensifai.com",
        cookies={SESSION_COOKIE_NAME: cookie_val},
    ) as client:
        r0 = await client.get("/api/v1/permissions")
        assert r0.status_code == 200
        assert r0.json()["read_only_mode"] is True
        assert r0.json()["permissions"]["allow_entity_writes"] is False

        # Enable entity writes & deletes via panel API (requires Origin header)
        r1 = await client.patch(
            "/api/v1/permissions",
            headers=headers,
            json={"allow_entity_writes": True, "allow_entity_deletes": True},
        )
        assert r1.status_code == 200
        assert r1.json()["read_only_mode"] is False
        assert r1.json()["permissions"]["allow_entity_writes"] is True

        tools_resp = await client.get("/api/v1/tools")
        assert tools_resp.status_code == 200
        tools_map = {t["name"]: t for t in tools_resp.json()["tools"]}
        assert tools_map["upsert_entity"]["enabled"] is True
        assert tools_map["delete_entity"]["enabled"] is True
        assert tools_map["create_subscription"]["enabled"] is False

        # Toggle per-broker permissions cleanly
        rb = await client.patch(
            "/api/v1/connections/b-panel/permissions",
            headers=headers,
            json={"allow_writes": True, "allow_temporal": False},
        )
        assert rb.status_code == 200
        assert rb.json()["allow_writes"] is True
        assert rb.json()["allow_temporal"] is False
