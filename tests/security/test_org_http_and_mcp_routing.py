"""Security & routing tests for Org HTTP APIs, OIDC isolation, CSRF & MCP workspace routing."""

from __future__ import annotations

import base64
import time
from typing import Any

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from contextbridge.adapters.inbound.mcp.auth import resolve_mcp_workspace_target
from contextbridge.adapters.outbound.logto_oidc import LogtoOidcAdapter
from contextbridge.adapters.outbound.postgres import InMemoryRepository
from contextbridge.domain import (
    SCOPE_NGSI_READ,
    Organization,
    OrganizationMember,
    OrgRole,
    Principal,
)


def _build_test_oidc() -> tuple[LogtoOidcAdapter, dict[str, Any], dict[str, str]]:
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
                "kid": "k1",
                "n": b64u(pub.n),
                "e": b64u(pub.e),
            }
        ]
    }
    state_cfg = {"sub": "new-saas-user", "email": "founder@twin.eu", "name": "Founder", "nonce": ""}

    def oidc_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/.well-known/openid-configuration"):
            return httpx.Response(
                200,
                json={
                    "issuer": "https://logto.eu/oidc",
                    "authorization_endpoint": "https://logto.eu/oidc/auth",
                    "token_endpoint": "https://logto.eu/oidc/token",
                    "jwks_uri": "https://logto.eu/oidc/jwks",
                    "userinfo_endpoint": "https://logto.eu/oidc/me",
                    "end_session_endpoint": "https://logto.eu/oidc/session/end",
                },
            )
        if request.url.path.endswith("/oidc/token"):
            tok = jwt.encode(
                {
                    "sub": state_cfg["sub"],
                    "iss": "https://logto.eu/oidc",
                    "aud": "app-client",
                    "nonce": state_cfg["nonce"],
                    "iat": int(time.time()),
                    "exp": int(time.time()) + 600,
                    "email": state_cfg["email"],
                    "email_verified": True,
                    "name": state_cfg["name"],
                },
                priv,
                algorithm="RS256",
                headers={"kid": "k1"},
            )
            return httpx.Response(200, json={"access_token": "at", "id_token": tok})
        return httpx.Response(404)

    class TestOidcAdapter(LogtoOidcAdapter):
        async def create_login_redirect(self, *, redirect_uri: str) -> tuple[str, Any]:
            url, attempt = await super().create_login_redirect(redirect_uri=redirect_uri)
            state_cfg["nonce"] = attempt.nonce
            return url, attempt

        async def exchange_code(self, *, code: str, attempt: Any, jwks_dict: Any = None) -> Any:
            return await super().exchange_code(code=code, attempt=attempt, jwks_dict=jwks_doc)

    adapter = TestOidcAdapter(
        endpoint="https://logto.eu",
        client_id="app-client",
        client_secret="secret",
        transport=httpx.MockTransport(oidc_handler),
    )
    return adapter, state_cfg, {"kid": "k1"}


async def test_mcp_workspace_target_header_validates_membership() -> None:
    repo = InMemoryRepository()
    await repo.upsert_organization(
        Organization(org_id="org-1", slug="o1", display_name="Org 1", owner_subject="u1")
    )
    await repo.create_workspace(
        org_id="org-1",
        installation_id="ws-1",
        slug="ws1",
        display_name="WS 1",
        marketplace_enforced=True,
    )
    await repo.upsert_organization(
        Organization(org_id="org-2", slug="o2", display_name="Org 2", owner_subject="u2")
    )
    await repo.create_workspace(
        org_id="org-2",
        installation_id="ws-2",
        slug="ws2",
        display_name="WS 2",
        marketplace_enforced=True,
    )
    await repo.upsert_organization_member(
        OrganizationMember(
            org_id="org-1",
            issuer="https://logto.eu/oidc",
            external_subject="u1",
            role=OrgRole.OPERATOR,
        )
    )

    principal = Principal(
        subject="u1",
        issuer="https://logto.eu/oidc",
        client_id="claude",
        installation_id="ws-1",
        scopes=(SCOPE_NGSI_READ,),
    )
    # Member succeeds
    resolved = await resolve_mcp_workspace_target(
        principal=principal,
        repository=repo,
        requested_workspace="ws-1",
    )
    assert resolved.installation_id == "ws-1"
    assert "operator" in resolved.roles

    # Non-member targeting Org 2 workspace rejected
    import pytest

    from contextbridge.domain import DomainError

    with pytest.raises(DomainError) as exc_nm:
        await resolve_mcp_workspace_target(
            principal=principal,
            repository=repo,
            requested_workspace="ws-2",
        )
    assert exc_nm.value.http_status == 403
