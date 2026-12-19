"""Security tests for single-use, payload-hashed human write approval workflow (P0-004)."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from contextbridge.adapters.inbound.http.api import create_http_router
from contextbridge.adapters.inbound.http.app import create_asgi_app
from contextbridge.adapters.inbound.http.session import (
    SESSION_COOKIE_NAME,
    InMemoryDashboardSessionManager,
)
from contextbridge.adapters.inbound.http.webhooks import create_webhook_router
from contextbridge.adapters.inbound.mcp.server import create_mcp_server
from contextbridge.adapters.outbound.ngsi_ld import OrionLdAdapter
from contextbridge.adapters.outbound.postgres import InMemoryRepository, PostgresRepository
from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter
from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
from contextbridge.application import ContextBridgeService
from contextbridge.domain import (
    BrokerProfile,
    BrokerVendor,
    DomainError,
    EntityPatchCommand,
    EntityWriteCommand,
    ErrorCode,
    Installation,
    InstallationPermissions,
    Principal,
)
from contextbridge.infrastructure.logging import StructlogAuditAdapter


async def test_confirm_true_cannot_bypass_human_approval_and_replay_or_tamper_fail() -> None:
    broker_calls: list[tuple[str, str]] = []

    def broker_handler(request: httpx.Request) -> httpx.Response:
        broker_calls.append((request.method, request.url.path))
        if request.method == "POST":
            return httpx.Response(201)
        if request.method == "PATCH":
            return httpx.Response(204)
        return httpx.Response(200, json=[])

    repo = InMemoryRepository()
    sdm = OfflineSmartDataModelsAdapter()
    secret_store = EnvSecretStoreAdapter()
    await repo.update_installation_permissions(
        "inst-sec",
        InstallationPermissions(allow_entity_writes=True, allow_entity_deletes=True),
    )
    await repo.upsert_broker(
        BrokerProfile(
            broker_id="b-rw",
            installation_id="inst-sec",
            display_name="RW Broker",
            vendor=BrokerVendor.ORION_LD,
            base_url="https://orion.customer.eu",
            allowed_tenants=("eu-de",),
            allowed_context_urls=(),
            allow_writes=True,
            allow_deletes=True,
        )
    )
    service = ContextBridgeService(
        repository=repo,
        secret_store=secret_store,
        sdm_port=sdm,
        audit=StructlogAuditAdapter(),
        adapters={
            BrokerVendor.ORION_LD: OrionLdAdapter(transport=httpx.MockTransport(broker_handler))
        },
    )
    requester = Principal(
        subject="agent-caller-1",
        issuer="https://auth.sensifai.com/oidc",
        client_id="mcp-client",
        installation_id="inst-sec",
        scopes=frozenset({"ngsi:read", "ngsi:write"}),
        allowed_tenants=("eu-de",),
    )
    other_requester = Principal(
        subject="agent-caller-2",
        issuer="https://auth.sensifai.com/oidc",
        client_id="mcp-client",
        installation_id="inst-sec",
        scopes=frozenset({"ngsi:read", "ngsi:write"}),
        allowed_tenants=("eu-de",),
    )

    entity_payload = {
        "id": "urn:ngsi-ld:Sensor:Temp1",
        "type": "TemperatureSensor",
        "temperature": {"type": "Property", "value": 21.5},
    }

    # 1. Passing confirm=True alone MUST NOT mutate the broker; creates pending transaction
    with pytest.raises(DomainError) as exc_req:
        await service.upsert_entity(
            principal=requester,
            command=EntityWriteCommand(
                broker_id="b-rw",
                tenant="eu-de",
                entity=entity_payload,
                confirm=True,
            ),
        )
    assert exc_req.value.code == ErrorCode.APPROVAL_REQUIRED
    assert exc_req.value.details is not None
    approval_id = exc_req.value.details["approval_id"]
    assert broker_calls == []

    # 2. Cannot execute while still PENDING
    with pytest.raises(DomainError) as exc_pending:
        await service.upsert_entity(
            principal=requester,
            command=EntityWriteCommand(
                broker_id="b-rw",
                tenant="eu-de",
                entity=entity_payload,
                approval_id=approval_id,
            ),
        )
    assert exc_pending.value.code == ErrorCode.APPROVAL_REQUIRED

    # 3. Approve via trusted HTTP Admin API (requires browser DashboardSession + Origin)
    session_mgr = InMemoryDashboardSessionManager(session_secret="a" * 40)
    _, cookie_val = await session_mgr.create_session(
        issuer="https://auth.sensifai.com/oidc",
        subject="human-operator-9",
        installation_id="inst-sec",
    )
    # Dashboard requests re-read membership: the session user is an admin of the org.
    from contextbridge.domain import OrganizationMember, OrgRole

    await repo.upsert_organization_member(
        OrganizationMember(
            org_id="org-inst-sec",
            issuer="https://auth.sensifai.com/oidc",
            external_subject="human-operator-9",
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
            default_installation_id="inst-sec",
            allow_local_http_brokers=False,
        ),
        webhook_router=create_webhook_router(
            repository=repo,
        ),
        allowed_hosts=["ngsi-mcp.sensifai.com"],
        allowed_origins=["https://ngsi-mcp.sensifai.com"],
    )

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="https://ngsi-mcp.sensifai.com",
        ) as anon_client:
            # Unauthenticated / machine client without DashboardSession cookie is blocked
            unauth = await anon_client.post(
                f"/api/v1/approvals/{approval_id}/approve",
                headers={"Origin": "https://ngsi-mcp.sensifai.com"},
            )
            assert unauth.status_code == 401

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="https://ngsi-mcp.sensifai.com",
            cookies={SESSION_COOKIE_NAME: cookie_val},
        ) as admin_client:
            listed = await admin_client.get("/api/v1/approvals")
            assert listed.status_code == 200
            assert listed.json()["approvals"][0]["approval_id"] == approval_id

            approved = await admin_client.post(
                f"/api/v1/approvals/{approval_id}/approve",
                headers={"Origin": "https://ngsi-mcp.sensifai.com"},
                json={"decision_note": "Verified maintenance window"},
            )
            assert approved.status_code == 200
            assert approved.json()["approval"]["approver_subject"] == "human-operator-9"
            assert approved.json()["approval"]["status"] == "approved"

    # 4. Cross-requester hijack MUST fail
    with pytest.raises(DomainError) as exc_hijack:
        await service.upsert_entity(
            principal=other_requester,
            command=EntityWriteCommand(
                broker_id="b-rw",
                tenant="eu-de",
                entity=entity_payload,
                approval_id=approval_id,
            ),
        )
    assert exc_hijack.value.code == ErrorCode.FORBIDDEN

    # 5. Tampered payload MUST fail SHA-256 verification
    tampered_entity = {
        "id": "urn:ngsi-ld:Sensor:Temp1",
        "type": "TemperatureSensor",
        "temperature": {"type": "Property", "value": 999.9},
    }
    with pytest.raises(DomainError) as exc_tamper:
        await service.upsert_entity(
            principal=requester,
            command=EntityWriteCommand(
                broker_id="b-rw",
                tenant="eu-de",
                entity=tampered_entity,
                approval_id=approval_id,
            ),
        )
    assert exc_tamper.value.code == ErrorCode.FORBIDDEN
    assert broker_calls == []

    # 6. Authorized caller + exact payload executes once cleanly
    res_ok = await service.upsert_entity(
        principal=requester,
        command=EntityWriteCommand(
            broker_id="b-rw",
            tenant="eu-de",
            entity=entity_payload,
            approval_id=approval_id,
        ),
    )
    assert res_ok["status"] == "created"
    assert broker_calls == [("POST", "/ngsi-ld/v1/entities")]

    # 7. Replay of consumed single-use approval_id MUST fail
    with pytest.raises(DomainError) as exc_replay:
        await service.upsert_entity(
            principal=requester,
            command=EntityWriteCommand(
                broker_id="b-rw",
                tenant="eu-de",
                entity=entity_payload,
                approval_id=approval_id,
            ),
        )
    assert exc_replay.value.code == ErrorCode.APPROVAL_REQUIRED

    # 8. Audit trail proves both requester + approver + approval_id captured
    audits = await repo.list_audit_events("inst-sec", limit=20)
    allow_upsert = next(a for a in audits if a.action == "upsert_entity" and a.decision == "ALLOW")
    assert allow_upsert.subject == "agent-caller-1"
    assert allow_upsert.metadata == {
        "approval_id": approval_id,
        "approver_subject": "human-operator-9",
    }

    # 9. Expired approval MUST fail
    with pytest.raises(DomainError) as exc_patch:
        await service.patch_entity(
            principal=requester,
            command=EntityPatchCommand(
                broker_id="b-rw",
                entity_id="urn:ngsi-ld:Sensor:Temp1",
                tenant="eu-de",
                attributes={"temperature": {"type": "Property", "value": 22.0}},
            ),
        )
    patch_apr_id = exc_patch.value.details["approval_id"]  # type: ignore[index]
    await repo.decide_write_approval(
        "inst-sec",
        approval_id=patch_apr_id,
        approver_subject="human-operator-9",
        approve=True,
    )
    from dataclasses import replace

    stored_apr = repo.approvals[("inst-sec", patch_apr_id)]
    repo.approvals[("inst-sec", patch_apr_id)] = replace(
        stored_apr, expires_at=datetime.now(UTC) - timedelta(seconds=10)
    )
    with pytest.raises(DomainError) as exc_exp:
        await service.patch_entity(
            principal=requester,
            command=EntityPatchCommand(
                broker_id="b-rw",
                entity_id="urn:ngsi-ld:Sensor:Temp1",
                tenant="eu-de",
                attributes={"temperature": {"type": "Property", "value": 22.0}},
                approval_id=patch_apr_id,
            ),
        )
    assert exc_exp.value.code == ErrorCode.APPROVAL_REQUIRED


@pytest.mark.skipif(
    os.environ.get("CONTEXTBRIDGE_RUN_LIVE_INTEGRATION") != "1",
    reason="Set CONTEXTBRIDGE_RUN_LIVE_INTEGRATION=1 with Postgres 17 running.",
)
async def test_postgres_write_approval_single_use_and_rejection() -> None:
    pg_url = os.environ.get(
        "CONTEXTBRIDGE_TEST_DATABASE_URL",
        "postgresql+asyncpg://contextbridge:contextbridge_dev_pw@127.0.0.1:15432/contextbridge",
    )
    engine = create_async_engine(pg_url, echo=False)
    try:
        sf: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False)
        repo = PostgresRepository(sf)
        await repo.ensure_installation(
            Installation(installation_id="inst-apr-pg", display_name="Approval PG Test")
        )
        await repo.update_installation_permissions(
            "inst-apr-pg",
            InstallationPermissions(allow_entity_writes=True, allow_entity_deletes=True),
        )
        await repo.upsert_broker(
            BrokerProfile(
                broker_id="b-apr-pg",
                installation_id="inst-apr-pg",
                display_name="PG Approval Broker",
                vendor=BrokerVendor.ORION_LD,
                base_url="https://orion.customer.eu",
                allowed_tenants=(),
                allowed_context_urls=(),
                allow_writes=True,
                allow_deletes=True,
            )
        )
        calls: list[str] = []

        def ok_handler(request: httpx.Request) -> httpx.Response:
            calls.append(request.method)
            return httpx.Response(204)

        service = ContextBridgeService(
            repository=repo,
            secret_store=EnvSecretStoreAdapter(),
            sdm_port=OfflineSmartDataModelsAdapter(),
            audit=StructlogAuditAdapter(),
            adapters={
                BrokerVendor.ORION_LD: OrionLdAdapter(transport=httpx.MockTransport(ok_handler))
            },
        )
        principal = Principal(
            subject="pg-agent",
            issuer="local",
            client_id="cli",
            installation_id="inst-apr-pg",
            scopes=frozenset({"ngsi:read", "ngsi:write"}),
        )
        with pytest.raises(DomainError) as exc:
            await service.delete_entity(
                principal=principal,
                broker_id="b-apr-pg",
                entity_id="urn:ngsi-ld:Sensor:Del1",
                confirm=True,
            )
        apr_id = exc.value.details["approval_id"]  # type: ignore[index]
        decided = await repo.decide_write_approval(
            "inst-apr-pg",
            approval_id=apr_id,
            approver_subject="pg-human-reviewer",
            approve=True,
        )
        assert decided.approver_subject == "pg-human-reviewer"

        out = await service.delete_entity(
            principal=principal,
            broker_id="b-apr-pg",
            entity_id="urn:ngsi-ld:Sensor:Del1",
            approval_id=apr_id,
        )
        assert out["status"] == "deleted"
        assert calls == ["DELETE"]

        # Replay in Postgres MUST fail closed
        with pytest.raises(DomainError) as exc_replay:
            await service.delete_entity(
                principal=principal,
                broker_id="b-apr-pg",
                entity_id="urn:ngsi-ld:Sensor:Del1",
                approval_id=apr_id,
            )
        assert exc_replay.value.code == ErrorCode.APPROVAL_REQUIRED
    finally:
        await engine.dispose()
