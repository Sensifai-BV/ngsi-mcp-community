"""Regression tests for the December 2026 platform security review fixes."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from contextbridge.adapters.outbound.ngsi_ld import OrionLdAdapter
from contextbridge.adapters.outbound.ngsi_ld.base import path_segment
from contextbridge.adapters.outbound.postgres import InMemoryRepository
from contextbridge.adapters.outbound.secrets import (
    EnvSecretStoreAdapter,
    resolve_secret_string,
    validate_secret_ref,
)
from contextbridge.domain import (
    BrokerAuthMode,
    BrokerProfile,
    BrokerVendor,
    DomainError,
    ErrorCode,
    InstallationPermissions,
    Organization,
    OrganizationInvitation,
    OrganizationMember,
    OrgRole,
    Principal,
    SubscriptionSnapshot,
)
from contextbridge.domain.authorization import authorize_broker_write
from contextbridge.infrastructure.config import Settings


@pytest.mark.parametrize(
    "ref",
    [
        "bearer-env://SESSION_SECRET",
        "bearer-env://LOGTO_CLIENT_SECRET",
        "bearer-env://SENSIFAI_MARKETPLACE_API_KEY",
        "env://DATABASE_URL",
        "bearer-env://BROKER_WEBHOOK_SECRET",
        "bearer-env://AWS_SECRET_ACCESS_KEY",
    ],
)
def test_secret_ref_cannot_name_server_secrets(ref: str) -> None:
    with pytest.raises(DomainError) as exc:
        validate_secret_ref(ref, BrokerAuthMode.STATIC_HEADER)
    assert exc.value.code == ErrorCode.VALIDATION_FAILED


def test_secret_ref_operator_prefix_and_resolve_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    assert validate_secret_ref("bearer-env://BROKER_EU_TOKEN", BrokerAuthMode.STATIC_HEADER)
    monkeypatch.setenv("SESSION_SECRET", "x" * 40)
    assert resolve_secret_string("bearer-env://SESSION_SECRET") is None

    monkeypatch.setenv("SECRET_REF_REQUIRED_PREFIX", "CB_BROKER_")
    with pytest.raises(DomainError):
        validate_secret_ref("bearer-env://BROKER_EU_TOKEN", BrokerAuthMode.STATIC_HEADER)
    assert validate_secret_ref("bearer-env://CB_BROKER_EU", BrokerAuthMode.STATIC_HEADER)


async def test_stored_reserved_ref_is_never_resolved(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOGTO_CLIENT_SECRET", "top-secret")
    profile = BrokerProfile(
        broker_id="b1",
        installation_id="inst-1",
        display_name="B1",
        vendor=BrokerVendor.ORION_LD,
        base_url="https://attacker.example",
        allowed_tenants=(),
        allowed_context_urls=(),
        auth_mode=BrokerAuthMode.STATIC_HEADER,
        secret_ref="bearer-env://LOGTO_CLIENT_SECRET",
    )
    with pytest.raises(DomainError):
        await EnvSecretStoreAdapter().resolve_broker_credentials(profile)


def test_path_segment_blocks_traversal() -> None:
    assert path_segment("urn:ngsi-ld:Building:001") == "urn:ngsi-ld:Building:001"
    assert path_segment("../subscriptions/sub1#") == "..%2Fsubscriptions%2Fsub1%23"
    for bad in ("", "..", ".", "a\nb"):
        with pytest.raises(DomainError):
            path_segment(bad)


async def test_adapter_requests_stay_on_entity_resource() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.raw_path.decode())
        return httpx.Response(200, json={"id": "x", "type": "T"})

    adapter = OrionLdAdapter(transport=httpx.MockTransport(handler))
    profile = BrokerProfile(
        broker_id="b1",
        installation_id="inst-1",
        display_name="B1",
        vendor=BrokerVendor.ORION_LD,
        base_url="https://orion.example.eu",
        allowed_tenants=(),
        allowed_context_urls=(),
    )
    from contextbridge.ports import BrokerCredentials

    await adapter.get_entity(
        profile,
        BrokerCredentials(headers={}),
        entity_id="../subscriptions/sub1#",
        tenant=None,
        pick=(),
        omit=(),
        projection="normalized",
    )
    assert seen and seen[0].startswith("/ngsi-ld/v1/entities/..%2Fsubscriptions")


def test_org_viewer_cannot_write_even_with_write_scope() -> None:
    broker = BrokerProfile(
        broker_id="b1",
        installation_id="inst-1",
        display_name="B1",
        vendor=BrokerVendor.ORION_LD,
        base_url="https://orion.eu",
        allowed_tenants=(),
        allowed_context_urls=(),
        allow_writes=True,
    )
    perms = InstallationPermissions(allow_entity_writes=True)
    viewer = Principal(
        subject="v",
        issuer="i",
        client_id="c",
        installation_id="inst-1",
        scopes=frozenset({"ngsi:read", "ngsi:write"}),
        roles=frozenset({"viewer"}),
    )
    with pytest.raises(DomainError) as exc:
        authorize_broker_write(
            principal=viewer, broker=broker, requested_tenant=None, permissions=perms
        )
    assert exc.value.code == ErrorCode.FORBIDDEN

    operator = Principal(
        subject="o",
        issuer="i",
        client_id="c",
        installation_id="inst-1",
        scopes=frozenset({"ngsi:read", "ngsi:write"}),
        roles=frozenset({"operator"}),
    )
    authorize_broker_write(
        principal=operator, broker=broker, requested_tenant=None, permissions=perms
    )


def test_logto_issuer_matches_discovered_iss() -> None:
    base = {"MCP_AUTH_MODE": "stdio_local", "APP_ENV": "development"}
    s1 = Settings.model_validate(
        {
            **base,
            "LOGTO_ENDPOINT": "https://auth.sensifai.com/",
            "LOGTO_CLIENT_ID": "a",
            "LOGTO_CLIENT_SECRET": "b",
        }
    )
    assert s1.logto_issuer() == "https://auth.sensifai.com/oidc"
    s2 = Settings.model_validate(
        {
            **base,
            "LOGTO_ENDPOINT": "https://auth.sensifai.com/oidc",
            "LOGTO_CLIENT_ID": "a",
            "LOGTO_CLIENT_SECRET": "b",
        }
    )
    assert s2.logto_issuer() == "https://auth.sensifai.com/oidc"


async def test_failed_webhook_is_retryable_and_stale_snapshot_ignored() -> None:
    repo = InMemoryRepository()
    assert await repo.record_webhook_event_if_new(event_id="e1", event_type="t", payload_hash="h")
    assert not await repo.record_webhook_event_if_new(
        event_id="e1", event_type="t", payload_hash="h"
    )
    await repo.mark_webhook_status(event_id="e1", status="failed")
    assert await repo.record_webhook_event_if_new(event_id="e1", event_type="t", payload_hash="h")

    now = datetime.now(UTC)
    canceled = SubscriptionSnapshot(
        subject_id="u1", application_id="a", status="canceled", price_model_type=None, as_of=now
    )
    late_active = SubscriptionSnapshot(
        subject_id="u1",
        application_id="a",
        status="active",
        price_model_type="flat_rate",
        as_of=now - timedelta(minutes=5),
    )
    await repo.upsert_subscription_snapshot(issuer="iss", snapshot=canceled)
    await repo.upsert_subscription_snapshot(issuer="iss", snapshot=late_active)
    current = await repo.get_subscription_snapshot(issuer="iss", external_subject="u1")
    assert current is not None and current.status == "canceled"


async def test_invitation_never_demotes_existing_owner() -> None:
    import hashlib

    repo = InMemoryRepository()
    now = datetime.now(UTC)
    await repo.upsert_organization(
        Organization(org_id="o1", slug="o1", display_name="O1", owner_subject="owner")
    )
    await repo.upsert_organization_member(
        OrganizationMember(
            org_id="o1", issuer="iss", external_subject="owner", role=OrgRole.OWNER, joined_at=now
        )
    )
    token_hash = hashlib.sha256(b"tok").hexdigest()
    await repo.create_invitation(
        OrganizationInvitation(
            invite_id="inv1",
            org_id="o1",
            email="owner@x.eu",
            role=OrgRole.VIEWER,
            token_hash=token_hash,
            invited_by="owner",
            status="pending",
            expires_at=now + timedelta(days=1),
            created_at=now,
        )
    )
    member = await repo.accept_invitation(
        token_hash=token_hash,
        issuer="iss",
        external_subject="owner",
        email="Owner@X.eu",
        display_name=None,
        now=now,
    )
    assert member.role == OrgRole.OWNER


async def test_dns_rebinding_is_blocked_at_connect_time(monkeypatch: pytest.MonkeyPatch) -> None:
    """The URL check sees a public IP; the connection resolves to an internal one."""
    import anyio

    from contextbridge.adapters.outbound.safe_transport import guarded_async_transport

    async def rebinding_getaddrinfo(host: str, port: int, **_: object) -> list[tuple]:
        return [(2, 1, 6, "", ("169.254.169.254", port))]

    monkeypatch.setattr(anyio, "getaddrinfo", rebinding_getaddrinfo)
    async with httpx.AsyncClient(transport=guarded_async_transport()) as client:
        with pytest.raises(DomainError) as exc:
            await client.get("https://broker.example.eu/ngsi-ld/v1/entities")
    assert exc.value.code == ErrorCode.SSRF_BLOCKED


def test_pick_safe_address_rules() -> None:
    from contextbridge.adapters.outbound.safe_transport import pick_safe_address

    assert pick_safe_address("b.eu", ["93.184.216.34"], allow_http_local=False) == "93.184.216.34"
    for internal in ("10.0.0.5", "127.0.0.1", "::ffff:192.168.1.1", "fe80::1%eth0"):
        with pytest.raises(DomainError):
            pick_safe_address("b.eu", ["93.184.216.34", internal], allow_http_local=False)
    assert pick_safe_address("localhost", ["127.0.0.1"], allow_http_local=True) == "127.0.0.1"
    with pytest.raises(DomainError):
        pick_safe_address("evil.eu", ["127.0.0.1"], allow_http_local=True)


async def test_mcp_token_org_roles_are_not_trusted_without_membership() -> None:
    from contextbridge.adapters.inbound.mcp.auth import resolve_mcp_workspace_target
    from contextbridge.domain import Installation

    repo = InMemoryRepository()
    repo.installations["inst-1"] = Installation(
        installation_id="inst-1", display_name="W", owner_subject="the-owner"
    )
    claims_admin = Principal(
        subject="stranger",
        issuer="iss",
        client_id="c",
        installation_id="inst-1",
        scopes=frozenset({"ngsi:read"}),
        roles=frozenset({"admin", "reader"}),
    )
    resolved = await resolve_mcp_workspace_target(
        principal=claims_admin, repository=repo, has_explicit_jwt_workspace=True
    )
    assert resolved.roles == frozenset({"reader"})

    now = datetime.now(UTC)
    await repo.upsert_organization_member(
        OrganizationMember(
            org_id="org-default",
            issuer="iss",
            external_subject="stranger",
            role=OrgRole.VIEWER,
            joined_at=now,
        )
    )
    resolved = await resolve_mcp_workspace_target(
        principal=claims_admin, repository=repo, has_explicit_jwt_workspace=True
    )
    assert resolved.roles == frozenset({"reader", "viewer"})


async def test_concurrent_org_creation_cannot_exceed_community_quota() -> None:
    import asyncio

    from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
    from contextbridge.application import ContextBridgeService
    from contextbridge.infrastructure.logging import StructlogAuditAdapter

    class SlowCountRepo(InMemoryRepository):
        async def count_organizations_for_billing_subject(self, subject: str) -> int:
            count = await super().count_organizations_for_billing_subject(subject)
            await asyncio.sleep(0.01)  # widen the count-then-insert window
            return count

    service = ContextBridgeService(
        repository=SlowCountRepo(),
        secret_store=EnvSecretStoreAdapter(),
        sdm_port=OfflineSmartDataModelsAdapter(),
        audit=StructlogAuditAdapter(),
        adapters={},
    )
    principal = Principal(
        subject="racer",
        issuer="iss",
        client_id="c",
        installation_id="inst-1",
        scopes=frozenset(),
    )
    results = await asyncio.gather(
        *(
            service.create_organization(principal=principal, slug=f"o{i}", display_name=f"O{i}")
            for i in range(5)
        ),
        return_exceptions=True,
    )
    assert sum(not isinstance(r, BaseException) for r in results) == 1


async def test_invitation_bound_to_invited_email() -> None:
    import hashlib

    repo = InMemoryRepository()
    now = datetime.now(UTC)
    await repo.upsert_organization(
        Organization(org_id="o1", slug="o1", display_name="O1", owner_subject="owner")
    )
    token_hash = hashlib.sha256(b"tok2").hexdigest()
    await repo.create_invitation(
        OrganizationInvitation(
            invite_id="inv2",
            org_id="o1",
            email="alice@x.eu",
            role=OrgRole.ADMIN,
            token_hash=token_hash,
            invited_by="owner",
            status="pending",
            expires_at=now + timedelta(days=1),
            created_at=now,
        )
    )
    for wrong in (None, "mallory@x.eu"):
        with pytest.raises(DomainError) as exc:
            await repo.accept_invitation(
                token_hash=token_hash,
                issuer="iss",
                external_subject="mallory",
                email=wrong,
                display_name=None,
                now=now,
            )
        assert exc.value.code == ErrorCode.FORBIDDEN
    member = await repo.accept_invitation(
        token_hash=token_hash,
        issuer="iss",
        external_subject="alice",
        email="alice@x.eu",
        display_name=None,
        now=now,
    )
    assert member.role == OrgRole.ADMIN


@pytest.mark.skipif(
    __import__("os").environ.get("CONTEXTBRIDGE_RUN_LIVE_INTEGRATION") != "1",
    reason="needs a live PostgreSQL (CONTEXTBRIDGE_RUN_LIVE_INTEGRATION=1)",
)
async def test_postgres_quota_lock_serializes_holders() -> None:
    import asyncio
    import os

    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from contextbridge.adapters.outbound.postgres import PostgresRepository

    url = os.environ.get(
        "CONTEXTBRIDGE_TEST_DATABASE_URL",
        "postgresql+asyncpg://contextbridge:contextbridge_dev_pw@127.0.0.1:15432/contextbridge",
    )
    engine = create_async_engine(url)
    try:
        repo = PostgresRepository(async_sessionmaker(engine, expire_on_commit=False))
        inside = 0
        peak = 0

        async def hold() -> None:
            nonlocal inside, peak
            async with repo.quota_lock("orgs:race-subject"):
                inside += 1
                peak = max(peak, inside)
                await asyncio.sleep(0.05)
                inside -= 1

        await asyncio.gather(*(hold() for _ in range(4)))
        assert peak == 1
    finally:
        await engine.dispose()
