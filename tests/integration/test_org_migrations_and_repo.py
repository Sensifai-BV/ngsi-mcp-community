"""Integration tests for Alembic 0008 migration backfill and multi-org repository operations."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from contextbridge.adapters.outbound.postgres import (
    InMemoryRepository,
    PostgresRepository,
)
from contextbridge.domain import (
    DomainError,
    Organization,
    OrganizationGroup,
    OrganizationInvitation,
    OrganizationMember,
    OrgRole,
    SubscriptionSnapshot,
)
from contextbridge.ports import UsageOutboxRecord

DB_URL = os.environ.get(
    "CONTEXTBRIDGE_TEST_DATABASE_URL",
    "postgresql+asyncpg://contextbridge:contextbridge_dev_pw@127.0.0.1:15432/contextbridge",
)
REPO_ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.skipif(
    os.environ.get("CONTEXTBRIDGE_RUN_LIVE_INTEGRATION") != "1",
    reason="Set CONTEXTBRIDGE_RUN_LIVE_INTEGRATION=1 with Postgres 17 running.",
)


def _run_alembic(*args: str) -> None:
    env = dict(os.environ, DATABASE_URL=DB_URL)
    proc = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alembic", *args],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"alembic {args} failed:\n{proc.stdout}\n{proc.stderr}"


async def test_alembic_0008_upgrade_backfill_and_downgrade() -> None:
    # A fresh database starts at base; bring it to head before exercising the 0008 round-trip.
    _run_alembic("upgrade", "head")
    _run_alembic("downgrade", "0007_oidc_pending_attempts")
    _run_alembic("upgrade", "head")

    engine = create_async_engine(DB_URL, pool_pre_ping=True)
    async with engine.begin() as conn:
        org_count = (await conn.execute(text("SELECT count(*) FROM organizations"))).scalar_one()
        assert org_count >= 1
        null_org = (
            await conn.execute(
                text("SELECT count(*) FROM installations WHERE organization_id IS NULL")
            )
        ).scalar_one()
        assert null_org == 0
    await engine.dispose()

    # Verify clean round-trip downgrade & re-upgrade
    _run_alembic("downgrade", "0007_oidc_pending_attempts")
    _run_alembic("upgrade", "head")


async def _exercise_org_repo(repo: InMemoryRepository | PostgresRepository) -> None:
    now = datetime.now(UTC)
    org = Organization(
        org_id="org-acme-eu",
        slug="acme-eu",
        display_name="ACME Industrial EU",
        owner_subject="owner-sub-1",
        billing_subject_id="billing-sub-1",
        require_distinct_approver=True,
        audit_retention_days=365,
        created_at=now,
    )
    saved_org = await repo.upsert_organization(org)
    assert saved_org.org_id == "org-acme-eu"

    ws = await repo.create_workspace(
        org_id="org-acme-eu",
        installation_id="ws-acme-prod",
        slug="prod",
        display_name="Berlin Production",
        environment="production",
        marketplace_enforced=True,
        owner_subject="owner-sub-1",
    )
    assert ws.organization_id == "org-acme-eu"
    assert ws.slug == "prod"

    owner_member = await repo.upsert_organization_member(
        OrganizationMember(
            org_id="org-acme-eu",
            issuer="https://logto.example/oidc",
            external_subject="owner-sub-1",
            email="owner@acme.eu",
            display_name="Owner One",
            role=OrgRole.OWNER,
            status="active",
            joined_at=now,
        )
    )
    assert owner_member.role == OrgRole.OWNER

    # Cannot demote sole owner
    with pytest.raises(DomainError):
        await repo.update_member_role(
            org_id="org-acme-eu",
            issuer="https://logto.example/oidc",
            external_subject="owner-sub-1",
            role=OrgRole.ADMIN,
        )

    # Invitation creation + atomic single-use acceptance via token_hash
    raw_token = "inv_tok_secret_123456"
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    inv = OrganizationInvitation(
        invite_id="inv-1",
        org_id="org-acme-eu",
        email="ops@acme.eu",
        role=OrgRole.OPERATOR,
        token_hash=token_hash,
        invited_by="owner-sub-1",
        status="pending",
        expires_at=now + timedelta(hours=24),
    )
    await repo.create_invitation(inv)
    member_from_invite = await repo.accept_invitation(
        token_hash=token_hash,
        issuer="https://logto.example/oidc",
        external_subject="ops-sub-2",
        email="ops@acme.eu",
        display_name="Operator Two",
        now=now,
    )
    assert member_from_invite.role == OrgRole.OPERATOR

    # Replay of same invitation token MUST fail
    with pytest.raises(DomainError):
        await repo.accept_invitation(
            token_hash=token_hash,
            issuer="https://logto.example/oidc",
            external_subject="ops-sub-3",
            email="other@acme.eu",
            display_name="Other",
            now=now,
        )

    # Org group & workspace ABAC rules & snapshot extended fields
    grp = await repo.upsert_organization_group(
        OrganizationGroup(
            group_id="grp-berlin",
            org_id="org-acme-eu",
            name="Berlin Plant Ops",
            allowed_broker_ids=("orion-berlin",),
            allowed_tenants=("plant-berlin",),
        )
    )
    assert grp.name == "Berlin Plant Ops"

    await repo.update_workspace_abac_rules(
        "ws-acme-prod",
        [{"rule_id": "mask-gps", "effect": "deny", "denied_attributes": ["location"]}],
    )
    loaded_ws = await repo.get_installation("ws-acme-prod")
    assert loaded_ws is not None
    assert loaded_ws.abac_rules_json is not None
    assert loaded_ws.abac_rules_json[0]["rule_id"] == "mask-gps"

    await repo.upsert_subscription_snapshot(
        issuer="https://logto.example/oidc",
        snapshot=SubscriptionSnapshot(
            subject_id="billing-sub-1",
            application_id="app-eu",
            status="active",
            price_model_type="flat_rate",
            as_of=now,
            subscription_id="sub_org_1",
            price_model_id="pm_business",
            price_model_name="Business",
        ),
    )
    loaded_snap = await repo.get_subscription_snapshot(
        issuer="https://logto.example/oidc", external_subject="billing-sub-1"
    )
    assert loaded_snap is not None
    assert loaded_snap.price_model_name == "Business"

    await repo.enqueue_usage_event(
        UsageOutboxRecord(
            identifier="usage-evt-org-1",
            subject_id="owner-sub-1",
            quantity=1,
            unit="call",
            created_at=now,
            price_id="pm_payg_1",
            billing_subject_id="billing-sub-1",
        )
    )
    pending = await repo.list_pending_usage_events(limit=10, subject_id="owner-sub-1")
    assert any(r.identifier == "usage-evt-org-1" and r.price_id == "pm_payg_1" for r in pending)


async def test_inmemory_and_postgres_org_repository_parity() -> None:
    await _exercise_org_repo(InMemoryRepository())

    _run_alembic("upgrade", "head")
    engine = create_async_engine(DB_URL, pool_pre_ping=True)
    sf = async_sessionmaker(engine, expire_on_commit=False)
    pg_repo = PostgresRepository(sf)
    try:
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM organizations WHERE org_id = 'org-acme-eu'"))
        await _exercise_org_repo(pg_repo)
    finally:
        async with engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM usage_outbox WHERE identifier = 'usage-evt-org-1'")
            )
            await conn.execute(text("DELETE FROM organizations WHERE org_id = 'org-acme-eu'"))
        await engine.dispose()
