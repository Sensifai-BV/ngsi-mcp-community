"""Security and HA regression tests for release blockers SEC-01, SEC-02, SEC-05, and OPS-01."""

from __future__ import annotations

import os
import uuid

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from contextbridge.adapters.inbound.http.api import create_http_router
from contextbridge.adapters.inbound.http.app import create_asgi_app
from contextbridge.adapters.inbound.http.session import (
    SESSION_COOKIE_NAME,
    DashboardSessionManager,
    InMemoryDashboardSessionManager,
)
from contextbridge.adapters.inbound.http.webhooks import create_webhook_router
from contextbridge.adapters.inbound.mcp.server import create_mcp_server
from contextbridge.adapters.outbound.logto_oidc import PendingAuthAttempt
from contextbridge.adapters.outbound.ngsi_ld import OrionLdAdapter
from contextbridge.adapters.outbound.postgres import InMemoryRepository
from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter
from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
from contextbridge.application import ContextBridgeService
from contextbridge.domain import (
    BrokerProfile,
    BrokerVendor,
    DomainError,
    EntityWriteCommand,
    Installation,
    InstallationPermissions,
    IoTAgentProtocol,
    Principal,
)
from contextbridge.infrastructure.logging import StructlogAuditAdapter


async def test_http_rbac_blocks_viewer_and_allows_single_approver() -> None:
    repo = InMemoryRepository()
    sdm = OfflineSmartDataModelsAdapter()
    secret_store = EnvSecretStoreAdapter()
    repo.installations["inst-rbac"] = Installation(
        installation_id="inst-rbac",
        display_name="RBAC Inst",
        permissions=InstallationPermissions(
            allow_reads=True, allow_entity_writes=True, require_write_confirmation=True
        ),
    )
    await repo.upsert_broker(
        BrokerProfile(
            broker_id="b-rbac",
            installation_id="inst-rbac",
            display_name="RBAC Broker",
            vendor=BrokerVendor.ORION_LD,
            base_url="https://orion.customer.eu",
            allowed_tenants=(),
            allowed_context_urls=(),
            allow_writes=True,
        )
    )
    service = ContextBridgeService(
        repository=repo,
        secret_store=secret_store,
        sdm_port=sdm,
        audit=StructlogAuditAdapter(),
        adapters={BrokerVendor.ORION_LD: OrionLdAdapter()},
    )
    requester_principal = Principal(
        subject="alice-user",
        issuer="https://auth.sensifai.com/oidc",
        client_id="mcp-cli",
        installation_id="inst-rbac",
        scopes=frozenset({"ngsi:read", "ngsi:write"}),
    )
    with pytest.raises(DomainError) as exc_req:
        await service.upsert_entity(
            principal=requester_principal,
            command=EntityWriteCommand(
                broker_id="b-rbac",
                entity={"id": "urn:ngsi-ld:Pump:1", "type": "Pump"},
            ),
        )
    approval_id = exc_req.value.details["approval_id"]  # type: ignore[index]

    session_mgr = InMemoryDashboardSessionManager(session_secret="r" * 40)
    _, viewer_cookie = await session_mgr.create_session(
        issuer="https://auth.sensifai.com/oidc",
        subject="viewer-bob",
        installation_id="inst-rbac",
        roles=("viewer",),
    )
    _, self_admin_cookie = await session_mgr.create_session(
        issuer="https://auth.sensifai.com/oidc",
        subject="alice-user",
        installation_id="inst-rbac",
        roles=("admin",),
    )
    await session_mgr.create_session(
        issuer="https://auth.sensifai.com/oidc",
        subject="carol-admin",
        installation_id="inst-rbac",
        roles=("admin",),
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
            default_installation_id="inst-rbac",
            allow_local_http_brokers=False,
        ),
        webhook_router=create_webhook_router(
            repository=repo,
        ),
        allowed_hosts=["ngsi-mcp.sensifai.com"],
        allowed_origins=["https://ngsi-mcp.sensifai.com"],
    )
    origin_hdr = {"Origin": "https://ngsi-mcp.sensifai.com"}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="https://ngsi-mcp.sensifai.com",
        cookies={SESSION_COOKIE_NAME: viewer_cookie},
    ) as viewer_client:
        for method, path, body in (
            ("PATCH", "/api/v1/permissions", {"allow_entity_writes": False}),
            ("PATCH", "/api/v1/connections/b-rbac/permissions", {"allow_writes": False}),
            (
                "POST",
                "/api/v1/connections",
                {
                    "broker_id": "b-new",
                    "display_name": "New",
                    "vendor": BrokerVendor.ORION_LD.value,
                    "base_url": "https://broker2.customer.eu",
                },
            ),
            ("POST", f"/api/v1/approvals/{approval_id}/approve", {"decision_note": "viewer"}),
            (
                "POST",
                "/api/v1/iot-agents",
                {
                    "agent_id": "iot-1",
                    "display_name": "IoT",
                    "protocol": IoTAgentProtocol.JSON.value,
                    "base_url": "https://iot.customer.eu",
                },
            ),
            (
                "POST",
                "/api/v1/device-mappings",
                {
                    "agent_id": "iot-1",
                    "device_id": "d-1",
                    "entity_id": "urn:ngsi-ld:Pump:1",
                },
            ),
        ):
            resp = await viewer_client.request(method, path, headers=origin_hdr, json=body)
            assert resp.status_code == 403, f"Expected 403 for viewer on {method} {path}"

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="https://ngsi-mcp.sensifai.com",
        cookies={SESSION_COOKIE_NAME: self_admin_cookie},
    ) as self_client:
        self_approve = await self_client.post(
            f"/api/v1/approvals/{approval_id}/approve",
            headers=origin_hdr,
            json={"decision_note": "self-approve attempt"},
        )
        # Community Edition: an approver may approve their own request. Requiring a distinct
        # second approver ("four-eyes") is a Business Edition feature.
        assert self_approve.status_code == 200
        assert self_approve.json()["approval"]["status"] == "approved"


async def test_multi_tenant_broker_webhook_routing() -> None:
    repo = InMemoryRepository()
    sdm = OfflineSmartDataModelsAdapter()
    secret_store = EnvSecretStoreAdapter()
    repo.installations["inst-tenant-b"] = Installation(
        installation_id="inst-tenant-b", display_name="Tenant B"
    )
    await repo.upsert_broker(
        BrokerProfile(
            broker_id="b-tenant-b",
            installation_id="inst-tenant-b",
            display_name="Tenant B Broker",
            vendor=BrokerVendor.ORION_LD,
            base_url="https://b.customer.eu",
            allowed_tenants=("plant-b",),
            allowed_context_urls=(),
        )
    )
    service = ContextBridgeService(
        repository=repo,
        secret_store=secret_store,
        sdm_port=sdm,
        audit=StructlogAuditAdapter(),
        adapters={BrokerVendor.ORION_LD: OrionLdAdapter()},
    )
    app = create_asgi_app(
        mcp_server=create_mcp_server(service=service, sdm_port=sdm, allow_stdio_local=True),
        http_router=create_http_router(
            service=service,
            repository=repo,
            secret_store=secret_store,
            adapters={},
            session_manager=InMemoryDashboardSessionManager(session_secret="w" * 40),
            oidc_adapter=None,
            public_app_url="https://ngsi-mcp.sensifai.com",
            mcp_public_url="https://ngsi-mcp.sensifai.com/mcp",
            allowed_origins=["https://ngsi-mcp.sensifai.com"],
            default_installation_id="default",
            allow_local_http_brokers=False,
        ),
        webhook_router=create_webhook_router(
            repository=repo,
            broker_webhook_secret="hook_secret_tenant_b",
            default_installation_id="default",
        ),
        allowed_hosts=["ngsi-mcp.sensifai.com"],
        allowed_origins=["https://ngsi-mcp.sensifai.com"],
    )

    payload = {
        "id": "notif-tenant-b-1",
        "subscriptionId": "urn:ngsi-ld:Subscription:sub-b",
        "data": [{"id": "urn:ngsi-ld:Pump:9", "type": "Pump"}],
    }
    headers = {
        "X-ContextBridge-Webhook-Secret": "hook_secret_tenant_b",
        "NGSILD-Tenant": "plant-b",
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="https://ngsi-mcp.sensifai.com",
    ) as client:
        wrong_default = await client.post(
            "/webhooks/brokers/b-tenant-b", headers=headers, json=payload
        )
        assert wrong_default.status_code == 404

        scoped = await client.post(
            "/webhooks/installations/inst-tenant-b/brokers/b-tenant-b",
            headers=headers,
            json=payload,
        )
        assert scoped.status_code == 200
        assert scoped.json()["broker_id"] == "b-tenant-b"

    stored = await repo.list_broker_events("inst-tenant-b", broker_id="b-tenant-b", limit=5)
    assert len(stored) == 1
    assert stored[0].event_id == "notif-tenant-b-1"


@pytest.mark.skipif(
    os.environ.get("CONTEXTBRIDGE_RUN_LIVE_INTEGRATION") != "1",
    reason="Set CONTEXTBRIDGE_RUN_LIVE_INTEGRATION=1 with Postgres 17 running.",
)
async def test_postgres_oidc_pending_attempt_shared_across_replicas() -> None:
    pg_url = os.environ.get(
        "CONTEXTBRIDGE_TEST_DATABASE_URL",
        "postgresql+asyncpg://contextbridge:contextbridge_dev_pw@127.0.0.1:15432/contextbridge",
    )
    engine = create_async_engine(pg_url, echo=False)
    try:
        sf: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False)
        replica_a = DashboardSessionManager(session_secret="r" * 40, session_factory=sf)
        replica_b = DashboardSessionManager(session_secret="r" * 40, session_factory=sf)

        state = f"oidc-state-{uuid.uuid4().hex}"
        attempt = PendingAuthAttempt(
            state=state,
            nonce="nonce-shared-1",
            code_verifier="verifier-shared-12345",
            redirect_uri="https://ngsi-mcp.sensifai.com/api/v1/auth/callback",
        )
        await replica_a.store_pending_attempt(attempt)

        # Separate replica B consumes the state atomically
        consumed = await replica_b.consume_pending_attempt(state)
        assert consumed == attempt

        # Replay on replica A MUST fail closed
        assert await replica_a.consume_pending_attempt(state) is None
    finally:
        await engine.dispose()
