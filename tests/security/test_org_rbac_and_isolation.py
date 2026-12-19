"""Security tests for multi-org RBAC, Process SoD, inherited org billing & tier gates."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest

from contextbridge.adapters.outbound.ngsi_ld import OrionLdAdapter
from contextbridge.adapters.outbound.postgres import InMemoryRepository
from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter
from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
from contextbridge.application import ContextBridgeService
from contextbridge.domain import (
    ADMIN_ROLES,
    APPROVER_ROLES,
    SCOPE_NGSI_READ,
    SCOPE_NGSI_WRITE,
    BrokerAuthMode,
    BrokerProfile,
    BrokerVendor,
    DomainError,
    EntityQuery,
    EntityWriteCommand,
    ErrorCode,
    InstallationPermissions,
    Organization,
    OrganizationMember,
    OrgRole,
    Principal,
    SubscriptionSnapshot,
)
from contextbridge.infrastructure.logging import StructlogAuditAdapter


def _build_service(
    repo: InMemoryRepository,
    *,
    orion_entities: dict[str, dict[str, object]] | None = None,
) -> ContextBridgeService:
    entities = orion_entities or {
        "urn:ngsi-ld:Pump:7": {
            "id": "urn:ngsi-ld:Pump:7",
            "type": "Pump",
            "rpm": {"type": "Property", "value": 1200},
            "salary": {"type": "Property", "value": 99000},
        }
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/ngsi-ld/v1/entities":
            return httpx.Response(200, json=list(entities.values()))
        if request.method == "GET" and request.url.path.startswith("/ngsi-ld/v1/entities/"):
            eid = request.url.path.split("/")[-1]
            ent = entities.get(eid)
            return httpx.Response(200, json=ent) if ent else httpx.Response(404)
        if request.method == "PATCH" and request.url.path.startswith("/ngsi-ld/v1/entities/"):
            return httpx.Response(204)
        return httpx.Response(404)

    return ContextBridgeService(
        repository=repo,
        secret_store=EnvSecretStoreAdapter(),
        sdm_port=OfflineSmartDataModelsAdapter(),
        audit=StructlogAuditAdapter(),
        adapters={BrokerVendor.ORION_LD: OrionLdAdapter(transport=httpx.MockTransport(handler))},
    )


def test_operator_separated_from_admin_and_approver_roles() -> None:
    assert "operator" not in ADMIN_ROLES
    assert "operator" not in APPROVER_ROLES
    assert "approver" in APPROVER_ROLES
    assert "admin" in ADMIN_ROLES
    assert "owner" in ADMIN_ROLES


async def test_org_rbac_cross_org_isolation_and_inherited_billing() -> None:
    repo = InMemoryRepository()
    now = datetime.now(UTC)
    service = _build_service(repo)

    # Seed Org A (Team €149/mo) & Org B (Business €399/mo)
    await repo.upsert_organization(
        Organization(
            org_id="org-a",
            slug="org-a",
            display_name="Org Alpha",
            owner_subject="owner-a",
            billing_subject_id="billing-a",
            require_distinct_approver=True,
            created_at=now,
        )
    )
    await repo.create_workspace(
        org_id="org-a",
        installation_id="ws-a",
        slug="prod",
        display_name="WS Alpha",
        marketplace_enforced=True,
        owner_subject="owner-a",
    )
    await repo.upsert_organization_member(
        OrganizationMember(
            org_id="org-a",
            issuer="https://logto.eu/oidc",
            external_subject="owner-a",
            role=OrgRole.OWNER,
            joined_at=now,
        )
    )
    await repo.upsert_organization_member(
        OrganizationMember(
            org_id="org-a",
            issuer="https://logto.eu/oidc",
            external_subject="op-a",
            role=OrgRole.OPERATOR,
            joined_at=now,
        )
    )
    await repo.upsert_organization_member(
        OrganizationMember(
            org_id="org-a",
            issuer="https://logto.eu/oidc",
            external_subject="app-a",
            role=OrgRole.APPROVER,
            joined_at=now,
        )
    )
    await repo.upsert_subscription_snapshot(
        issuer="https://logto.eu/oidc",
        snapshot=SubscriptionSnapshot(
            subject_id="billing-a",
            application_id="app-eu",
            status="active",
            price_model_type="flat_rate",
            price_model_id="pm_team",
            price_model_name="Team",
            as_of=now,
        ),
    )

    await repo.upsert_organization(
        Organization(
            org_id="org-b",
            slug="org-b",
            display_name="Org Beta",
            owner_subject="owner-b",
            billing_subject_id="billing-b",
            created_at=now,
        )
    )
    await repo.create_workspace(
        org_id="org-b",
        installation_id="ws-b",
        slug="prod",
        display_name="WS Beta",
        marketplace_enforced=True,
        owner_subject="owner-b",
    )
    await repo.upsert_broker(
        BrokerProfile(
            broker_id="b1",
            installation_id="ws-a",
            display_name="Orion A",
            vendor=BrokerVendor.ORION_LD,
            base_url="https://orion-a.example.eu",
            allowed_tenants=("alpha",),
            allowed_context_urls=(),
            auth_mode=BrokerAuthMode.NONE,
            allow_writes=True,
        )
    )

    op_a = Principal(
        subject="op-a",
        issuer="https://logto.eu/oidc",
        client_id="mcp",
        installation_id="ws-a",
        scopes=(SCOPE_NGSI_READ, SCOPE_NGSI_WRITE),
        allowed_tenants=("alpha",),
        roles=frozenset({"operator"}),
    )
    approver_a = Principal(
        subject="app-a",
        issuer="https://logto.eu/oidc",
        client_id="ui",
        installation_id="ws-a",
        scopes=(SCOPE_NGSI_READ,),
        roles=frozenset({"approver"}),
    )

    # Invited operator inherits Org A's Team subscription cleanly & never enqueues PAYG usage
    page = await service.query_entities(
        principal=op_a,
        query=EntityQuery(broker_id="b1", tenant="alpha"),
    )
    assert len(page.entities) == 1
    assert len(repo.usage_outbox) == 0

    # Operator CANNOT update permissions or create invitations
    with pytest.raises(DomainError) as exc_perm:
        await service.update_installation_permissions(
            principal=op_a, permissions=InstallationPermissions(allow_reads=True)
        )
    assert exc_perm.value.http_status == 403

    with pytest.raises(DomainError) as exc_inv:
        await service.create_invitation(
            principal=approver_a, org_id="org-a", email="x@a.eu", role=OrgRole.VIEWER
        )
    assert exc_inv.value.http_status == 403

    # Cross-org isolation
    with pytest.raises(DomainError) as exc_cross:
        await service.list_workspaces(principal=op_a, org_id="org-b")
    assert exc_cross.value.http_status == 403

    # Change previews are available; device actuation itself is a Business Edition feature.
    preview = await service.preview_change_plan(
        principal=op_a,
        broker_id="b1",
        operation_type="actuation_command",
        target_id="urn:ngsi-ld:Pump:7",
        proposed_payload={"rpm": 1400},
        tenant="alpha",
    )
    assert preview["dry_run"] is True

    await repo.update_installation_permissions(
        "ws-a", InstallationPermissions(allow_entity_writes=True)
    )

    # Operator proposes write -> queued -> operators cannot approve -> approver approves
    with pytest.raises(DomainError) as exc_wait:
        await service.upsert_entity(
            principal=op_a,
            command=EntityWriteCommand(
                broker_id="b1",
                entity={"id": "urn:ngsi-ld:Pump:7", "type": "Pump"},
                tenant="alpha",
                confirm=True,
            ),
        )
    assert exc_wait.value.code == ErrorCode.APPROVAL_REQUIRED
    approval_id = exc_wait.value.details["approval_id"]

    with pytest.raises(DomainError):
        await service.decide_write_approval(principal=op_a, approval_id=approval_id, approve=True)

    approved = await service.decide_write_approval(
        principal=approver_a, approval_id=approval_id, approve=True
    )
    assert approved.approver_subject == "app-a"
