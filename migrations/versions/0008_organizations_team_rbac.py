"""Add organizations, team memberships, invitations, workspace scoping & billing metadata.

Revision ID: 0008_organizations_team_rbac
Revises: 0007_oidc_pending_attempts
Create Date: 2026-12-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_organizations_team_rbac"
down_revision: str | None = "0007_oidc_pending_attempts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "organizations",
        sa.Column("org_id", sa.String(length=128), primary_key=True),
        sa.Column("slug", sa.String(length=128), nullable=False, unique=True),
        sa.Column("display_name", sa.String(length=200), nullable=False),
        sa.Column("billing_subject_id", sa.String(length=256), nullable=True),
        sa.Column("owner_subject", sa.String(length=256), nullable=False),
        sa.Column(
            "require_distinct_approver",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "audit_retention_days",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("30"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_table(
        "organization_members",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "org_id",
            sa.String(length=128),
            sa.ForeignKey("organizations.org_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("issuer", sa.String(length=256), nullable=False),
        sa.Column("external_subject", sa.String(length=256), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=True),
        sa.Column("display_name", sa.String(length=200), nullable=True),
        sa.Column("role", sa.String(length=32), nullable=False, server_default="viewer"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
        sa.Column(
            "joined_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("invited_by", sa.String(length=256), nullable=True),
        sa.UniqueConstraint("org_id", "issuer", "external_subject", name="uq_org_member_identity"),
    )
    op.create_index(
        "ix_org_members_subject", "organization_members", ["issuer", "external_subject"]
    )

    op.create_table(
        "organization_invitations",
        sa.Column("invite_id", sa.String(length=128), primary_key=True),
        sa.Column(
            "org_id",
            sa.String(length=128),
            sa.ForeignKey("organizations.org_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("token_hash", sa.String(length=128), nullable=False, unique=True),
        sa.Column("invited_by", sa.String(length=256), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("accepted_by_subject", sa.String(length=256), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )

    op.create_table(
        "organization_groups",
        sa.Column("group_id", sa.String(length=128), primary_key=True),
        sa.Column(
            "org_id",
            sa.String(length=128),
            sa.ForeignKey("organizations.org_id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("allowed_broker_ids", sa.JSON(), nullable=False),
        sa.Column("allowed_tenants", sa.JSON(), nullable=False),
        sa.UniqueConstraint("org_id", "name", name="uq_org_group_name"),
    )

    op.create_table(
        "organization_group_members",
        sa.Column(
            "group_id",
            sa.String(length=128),
            sa.ForeignKey("organization_groups.group_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("issuer", sa.String(length=256), primary_key=True),
        sa.Column("external_subject", sa.String(length=256), primary_key=True),
    )

    op.add_column(
        "installations",
        sa.Column(
            "organization_id",
            sa.String(length=128),
            nullable=True,
            server_default="org-default",
        ),
    )
    op.add_column(
        "installations",
        sa.Column("slug", sa.String(length=128), nullable=False, server_default="default"),
    )
    op.add_column(
        "installations",
        sa.Column("environment", sa.String(length=32), nullable=False, server_default="production"),
    )
    op.add_column("installations", sa.Column("abac_rules_json", sa.JSON(), nullable=True))

    op.execute(
        sa.text(
            """
            INSERT INTO organizations (
                org_id, slug, display_name, billing_subject_id, owner_subject,
                require_distinct_approver, audit_retention_days, created_at
            )
            VALUES (
                'org-default', 'default', 'Default Organization', NULL, 'system-owner',
                TRUE, 30, NOW()
            )
            ON CONFLICT (org_id) DO NOTHING
            """
        )
    )
    # Backfill organizations from existing installations & copy account_identities into members
    op.execute(
        sa.text(
            """
            INSERT INTO organizations (
                org_id, slug, display_name, billing_subject_id, owner_subject,
                require_distinct_approver, audit_retention_days, created_at
            )
            SELECT
                'org-' || installation_id,
                LOWER(REPLACE(installation_id, '_', '-')),
                display_name,
                owner_subject,
                COALESCE(owner_subject, 'system-owner'),
                TRUE,
                30,
                created_at
            FROM installations
            ON CONFLICT (org_id) DO NOTHING
            """
        )
    )
    op.execute(
        sa.text(
            """
            UPDATE installations
            SET organization_id = 'org-' || installation_id,
                slug = LOWER(REPLACE(installation_id, '_', '-'))
            WHERE organization_id IS NULL
            """
        )
    )
    op.execute(
        sa.text(
            """
            INSERT INTO organization_members (
                org_id, issuer, external_subject, email, display_name, role, status, joined_at
            )
            SELECT
                'org-' || installation_id,
                issuer,
                external_subject,
                email,
                display_name,
                'owner',
                'active',
                created_at
            FROM account_identities
            ON CONFLICT (org_id, issuer, external_subject) DO NOTHING
            """
        )
    )
    op.alter_column("installations", "organization_id", nullable=False)
    op.create_foreign_key(
        "fk_installations_organization_id",
        "installations",
        "organizations",
        ["organization_id"],
        ["org_id"],
        ondelete="CASCADE",
    )

    op.add_column(
        "dashboard_sessions",
        sa.Column("active_org_id", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "marketplace_subscription_snapshot",
        sa.Column("subscription_id", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "marketplace_subscription_snapshot",
        sa.Column("price_model_id", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "marketplace_subscription_snapshot",
        sa.Column("price_model_name", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "usage_outbox",
        sa.Column("price_id", sa.String(length=128), nullable=True),
    )
    op.add_column(
        "usage_outbox",
        sa.Column("billing_subject_id", sa.String(length=256), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("usage_outbox", "billing_subject_id")
    op.drop_column("usage_outbox", "price_id")
    op.drop_column("marketplace_subscription_snapshot", "price_model_name")
    op.drop_column("marketplace_subscription_snapshot", "price_model_id")
    op.drop_column("marketplace_subscription_snapshot", "subscription_id")
    op.drop_column("dashboard_sessions", "active_org_id")
    op.drop_constraint("fk_installations_organization_id", "installations", type_="foreignkey")
    op.drop_column("installations", "abac_rules_json")
    op.drop_column("installations", "environment")
    op.drop_column("installations", "slug")
    op.drop_column("installations", "organization_id")
    op.drop_table("organization_group_members")
    op.drop_table("organization_groups")
    op.drop_table("organization_invitations")
    op.drop_index("ix_org_members_subject", table_name="organization_members")
    op.drop_table("organization_members")
    op.drop_table("organizations")
