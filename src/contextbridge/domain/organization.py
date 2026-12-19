"""Organization, workspace membership, invitation, and team group domain models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum


class OrgRole(StrEnum):
    """Canonical organization/workspace RBAC roles ordered by privilege."""

    VIEWER = "viewer"
    OPERATOR = "operator"
    APPROVER = "approver"
    ADMIN = "admin"
    OWNER = "owner"


ORG_ROLE_RANK: dict[OrgRole, int] = {
    OrgRole.VIEWER: 10,
    OrgRole.OPERATOR: 20,
    OrgRole.APPROVER: 30,
    OrgRole.ADMIN: 40,
    OrgRole.OWNER: 50,
}


def normalize_org_role(raw: str) -> OrgRole:
    cleaned = raw.strip().lower()
    if cleaned not in OrgRole._value2member_map_:
        raise ValueError(f"Unsupported organization role: {raw!r}")
    return OrgRole(cleaned)


@dataclass(frozen=True)
class Organization:
    """Top-level customer tenant owning billing, team membership & workspaces."""

    org_id: str
    slug: str
    display_name: str
    owner_subject: str
    billing_subject_id: str | None = None
    require_distinct_approver: bool = False
    audit_retention_days: int = 30
    created_at: datetime | None = None


@dataclass(frozen=True)
class OrganizationMember:
    """User membership and role binding inside an Organization."""

    org_id: str
    issuer: str
    external_subject: str
    role: OrgRole
    email: str | None = None
    display_name: str | None = None
    status: str = "active"
    joined_at: datetime | None = None
    invited_by: str | None = None


@dataclass(frozen=True)
class OrganizationInvitation:
    """Single-use hashed-token invitation to join an Organization."""

    invite_id: str
    org_id: str
    email: str
    role: OrgRole
    token_hash: str
    invited_by: str
    status: str = "pending"
    expires_at: datetime | None = None
    accepted_at: datetime | None = None
    accepted_by_subject: str | None = None
    created_at: datetime | None = None


@dataclass(frozen=True)
class OrganizationGroup:
    """Business+ scoped broker & tenant access group within an Organization."""

    group_id: str
    org_id: str
    name: str
    allowed_broker_ids: tuple[str, ...] = ()
    allowed_tenants: tuple[str, ...] = ()
    member_subjects: tuple[str, ...] = ()


def default_org_timestamp() -> datetime:
    return datetime.now(UTC)
