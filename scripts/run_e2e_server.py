"""Launch a real ContextBridge MCP FastAPI ASGI server + local stub OIDC IdP for Playwright E2E.

Does NOT modify or weaken production code paths: signs real OIDC ID tokens with RS256 and runs
the real Logto PKCE S256 login/callback flow against FastAPI serving ``web/dist``.
"""

from __future__ import annotations

import base64
import os
import time
from pathlib import Path
from typing import Any

import httpx
import jwt
import uvicorn
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from contextbridge.adapters.inbound.http.api import create_http_router
from contextbridge.adapters.inbound.http.app import create_asgi_app
from contextbridge.adapters.inbound.http.session import DashboardSessionManager
from contextbridge.adapters.inbound.http.webhooks import create_webhook_router
from contextbridge.adapters.inbound.mcp.server import create_mcp_server
from contextbridge.adapters.outbound.logto_oidc import LogtoOidcAdapter, OidcMetadata
from contextbridge.adapters.outbound.ngsi_ld import OrionLdAdapter, ScorpioAdapter, StellioAdapter
from contextbridge.adapters.outbound.postgres import InMemoryRepository, PostgresRepository
from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter
from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
from contextbridge.application import ContextBridgeService
from contextbridge.domain import BrokerVendor, Installation
from contextbridge.infrastructure.logging import StructlogAuditAdapter


def _build_e2e_app() -> Any:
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
                "kid": "e2e-k1",
                "n": b64u(pub.n),
                "e": b64u(pub.e),
            }
        ]
    }

    last_nonce: dict[str, str] = {"nonce": ""}

    def oidc_transport_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oidc/token"):
            id_token = jwt.encode(
                {
                    "sub": "e2e-operator-1",
                    "iss": "https://e2e-oidc.local/oidc",
                    "aud": "e2e-client",
                    "nonce": last_nonce["nonce"],
                    "iat": int(time.time()),
                    "exp": int(time.time()) + 600,
                    "email": "e2e@sensifai.eu",
                    "name": "E2E Operator",
                    "roles": ["admin"],
                },
                priv,
                algorithm="RS256",
                headers={"kid": "e2e-k1"},
            )
            return httpx.Response(200, json={"access_token": "e2e-at", "id_token": id_token})
        return httpx.Response(404)

    class E2eOidcAdapter(LogtoOidcAdapter):
        async def create_login_redirect(self, *, redirect_uri: str) -> tuple[str, Any]:
            _, attempt = await super().create_login_redirect(redirect_uri=redirect_uri)
            last_nonce["nonce"] = attempt.nonce
            # Redirect straight back to our callback on localhost
            return (
                f"http://127.0.0.1:18000/api/v1/auth/callback?code=e2e-code&state={attempt.state}",
                attempt,
            )

        async def exchange_code(self, *, code: str, attempt: Any, jwks_dict: Any = None) -> Any:
            return await super().exchange_code(code=code, attempt=attempt, jwks_dict=jwks_doc)

    oidc = E2eOidcAdapter(
        endpoint="https://e2e-oidc.local",
        client_id="e2e-client",
        client_secret="e2e-secret",  # noqa: S106 - mock IdP for local e2e only
        transport=httpx.MockTransport(oidc_transport_handler),
    )
    oidc._cached_meta = OidcMetadata(
        issuer="https://e2e-oidc.local/oidc",
        authorization_endpoint="https://e2e-oidc.local/oidc/auth",
        token_endpoint="https://e2e-oidc.local/oidc/token",  # noqa: S106
        userinfo_endpoint=None,
        jwks_uri="https://e2e-oidc.local/oidc/jwks",
        end_session_endpoint=None,
    )

    db_url = os.environ.get("DATABASE_URL")
    engine = create_async_engine(db_url, pool_pre_ping=True) if db_url else None
    sf = async_sessionmaker(engine, expire_on_commit=False) if engine is not None else None
    repo: InMemoryRepository | PostgresRepository = (
        PostgresRepository(sf) if sf is not None else InMemoryRepository()
    )
    session_mgr = DashboardSessionManager(
        session_secret="e2e_session_secret_" * 3,
        session_factory=sf,
    )

    async def _on_startup() -> None:
        if isinstance(repo, PostgresRepository):
            await repo.ensure_installation(
                Installation(installation_id="inst-e2e", display_name="E2E Installation")
            )

    async def _on_shutdown() -> None:
        if engine is not None:
            await engine.dispose()

    adapters = {
        BrokerVendor.ORION_LD: OrionLdAdapter(allow_http_local=True),
        BrokerVendor.SCORPIO: ScorpioAdapter(allow_http_local=True),
        BrokerVendor.STELLIO: StellioAdapter(allow_http_local=True),
    }
    sdm = OfflineSmartDataModelsAdapter()
    service = ContextBridgeService(
        repository=repo,
        secret_store=EnvSecretStoreAdapter(),
        sdm_port=sdm,
        audit=StructlogAuditAdapter(),
        adapters=adapters,
    )
    web_dist = str(Path(__file__).resolve().parents[1] / "web" / "dist")
    mcp_server = create_mcp_server(service=service, sdm_port=sdm, allow_stdio_local=True)
    return create_asgi_app(
        mcp_server=mcp_server,
        http_router=create_http_router(
            service=service,
            repository=repo,
            secret_store=EnvSecretStoreAdapter(),
            adapters=adapters,
            session_manager=session_mgr,
            oidc_adapter=oidc,
            public_app_url="http://127.0.0.1:18000",
            mcp_public_url="http://127.0.0.1:18000/mcp",
            allowed_origins=["http://127.0.0.1:18000", "http://127.0.0.1:*"],
            default_installation_id="inst-e2e",
            allow_local_http_brokers=True,
        ),
        webhook_router=create_webhook_router(
            repository=repo,
        ),
        allowed_hosts=["127.0.0.1:*", "localhost:*"],
        allowed_origins=["http://127.0.0.1:*", "http://localhost:*"],
        web_dist_dir=web_dist,
        extra_lifespan_hooks=(_on_startup, _on_shutdown),
    )


if __name__ == "__main__":
    uvicorn.run(_build_e2e_app(), host="127.0.0.1", port=18000, log_level="warning")
