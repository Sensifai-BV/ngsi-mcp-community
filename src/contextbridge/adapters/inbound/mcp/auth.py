"""MCP OAuth 2.1 Resource Server TokenVerifier (RFC 8707 / RFC 9068 / JWKS)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import httpx
import jwt

from contextbridge.domain import SCOPE_NGSI_READ, DomainError, ErrorCode, Principal
from contextbridge.infrastructure.jwks import AsyncJwksKeyResolver
from contextbridge.infrastructure.telemetry import METRICS, traced_span
from contextbridge.ports import RepositoryPort
from mcp.server.auth.provider import AccessToken, TokenVerifier


class OAuth2ResourceTokenVerifier(TokenVerifier):
    """Validates OAuth 2.1 Bearer JWTs bound to this MCP Resource Server's canonical audience.

    Enforces signature via JWKS, ``iss``, ``aud`` (RFC 8707), ``exp``, and ``nbf``.
    """

    def __init__(
        self,
        *,
        issuer: str,
        resource_audience: str,
        jwks_url: str | None = None,
        static_jwks: dict[str, Any] | None = None,
        default_installation_id: str = "default",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._issuer = issuer.rstrip("/")
        self._audience = resource_audience
        self._default_installation_id = default_installation_id
        self._jwks = AsyncJwksKeyResolver(
            jwks_url=jwks_url,
            static_jwks=static_jwks,
            transport=transport,
        )

    async def verify_token(self, token: str) -> AccessToken | None:
        with traced_span("auth.mcp.verify_token"):
            try:
                key = await self._jwks.resolve_signing_key(token)
                if key is None:
                    METRICS.record_auth_check(surface="mcp_oauth2", outcome="deny")
                    return None
                claims: dict[str, Any] = jwt.decode(
                    token,
                    key,
                    algorithms=["RS256", "ES256", "ES384", "ES512"],
                    audience=self._audience,
                    issuer=self._issuer,
                    options={"require": ["exp", "iss", "aud", "sub"]},
                )
            except jwt.PyJWTError:
                METRICS.record_auth_check(surface="mcp_oauth2", outcome="deny")
                return None

            raw_scope = claims.get("scope") or ""
            if isinstance(raw_scope, str):
                scopes = [s for s in raw_scope.split() if s]
            elif isinstance(raw_scope, list):
                scopes = [str(s) for s in raw_scope]
            else:
                scopes = []

            exp = claims.get("exp")
            expires_at = int(exp) if isinstance(exp, (int, float)) else None
            client_id = str(claims.get("azp") or claims.get("client_id") or claims["sub"])
            subject = str(claims["sub"])
            METRICS.record_auth_check(surface="mcp_oauth2", outcome="allow")

            return AccessToken(
                token=token,
                client_id=client_id,
                scopes=scopes,
                expires_at=expires_at,
                resource=self._audience,
                subject=subject,
                claims=claims,
            )


def principal_from_access_token(
    access_token: AccessToken | None,
    *,
    default_installation_id: str = "default",
    issuer: str = "local-stdio",
    allow_stdio_local: bool = False,
) -> Principal | None:
    """Convert an authenticated MCP AccessToken into a trusted domain Principal."""
    if access_token is None:
        if allow_stdio_local:
            return Principal(
                subject="local-stdio-operator",
                issuer=issuer,
                client_id="local-stdio",
                installation_id=default_installation_id,
                scopes=frozenset({SCOPE_NGSI_READ, "sdm:read"}),
                allowed_tenants=(),
                roles=frozenset({"reader"}),
            )
        return None

    claims = access_token.claims or {}
    installation_id = str(claims.get("installation_id") or default_installation_id)
    raw_tenants = claims.get("tenants") or claims.get("ngsild_tenants") or ()
    if isinstance(raw_tenants, str):
        tenants = tuple(t.strip() for t in raw_tenants.split(",") if t.strip())
    elif isinstance(raw_tenants, list):
        tenants = tuple(str(t).strip() for t in raw_tenants if str(t).strip())
    else:
        tenants = ()

    raw_roles = claims.get("roles") or ()
    role_set: set[str] = set()
    if isinstance(raw_roles, list):
        for r in raw_roles:
            if isinstance(r, dict) and r.get("name"):
                role_set.add(str(r["name"]))
            elif r:
                role_set.add(str(r))

    # Keycloak realm_access.roles & resource_access.<client>.roles compatibility
    realm_access = claims.get("realm_access")
    if isinstance(realm_access, dict) and isinstance(realm_access.get("roles"), list):
        role_set.update(str(r) for r in realm_access["roles"] if r)
    resource_access = claims.get("resource_access")
    if isinstance(resource_access, dict):
        client_entry = resource_access.get(access_token.client_id)
        if isinstance(client_entry, dict) and isinstance(client_entry.get("roles"), list):
            role_set.update(str(r) for r in client_entry["roles"] if r)

    raw_org = claims.get("organization") or claims.get("org_id")
    if not raw_org and isinstance(claims.get("organizations"), list) and claims["organizations"]:
        first_org = claims["organizations"][0]
        raw_org = first_org.get("name") if isinstance(first_org, dict) else first_org
    organization = str(raw_org).strip() if raw_org else None
    business_scope = str(claims["business_scope"]).strip() if claims.get("business_scope") else None

    return Principal(
        subject=access_token.subject or access_token.client_id,
        issuer=str(claims.get("iss") or issuer),
        client_id=access_token.client_id,
        installation_id=installation_id,
        scopes=frozenset(access_token.scopes),
        allowed_tenants=tenants,
        roles=frozenset(role_set),
        organization=organization,
        business_scope=business_scope,
    )


_ORG_ROLE_NAMES = frozenset({"viewer", "operator", "approver", "admin", "owner"})


async def resolve_mcp_workspace_target(
    *,
    principal: Principal,
    repository: RepositoryPort,
    requested_workspace: str | None = None,
    has_explicit_jwt_workspace: bool = False,
) -> Principal:
    """Resolve target workspace (installation_id) & validate active org membership."""
    target_ws = (requested_workspace or "").strip() or None
    if target_ws is None and not has_explicit_jwt_workspace:
        target_ws = await repository.get_default_workspace_for_user(
            issuer=principal.issuer, external_subject=principal.subject
        )
    resolved_ws = target_ws or principal.installation_id

    inst = await repository.get_installation(resolved_ws)
    if inst is None:
        if requested_workspace is not None:
            raise DomainError(
                code=ErrorCode.NOT_FOUND,
                message=f"Workspace '{resolved_ws}' was not found.",
                http_status=404,
            )
        return principal

    # Organization membership is authoritative for app roles. Org-role names in the IdP token
    # (viewer/operator/approver/admin/owner) are never trusted on their own: they are replaced by
    # the member's stored role, by "owner" for the installation owner, or dropped otherwise.
    token_roles = {r for r in principal.roles if r.strip().lower() not in _ORG_ROLE_NAMES}
    member = await repository.get_organization_member(
        org_id=inst.organization_id,
        issuer=principal.issuer,
        external_subject=principal.subject,
    )
    if member is not None and member.status == "active":
        app_roles = frozenset({*token_roles, member.role.value})
    elif inst.owner_subject == principal.subject:
        app_roles = frozenset({*token_roles, "owner"})
    elif inst.marketplace_enforced or requested_workspace is not None:
        raise DomainError(
            code=ErrorCode.FORBIDDEN,
            message="Caller is not an active member of target workspace organization.",
            http_status=403,
        )
    else:
        # Single-tenant self-hosted install without a membership row: scopes still apply, but
        # the caller gets no org role from its token.
        app_roles = frozenset(token_roles)

    return replace(
        principal,
        installation_id=resolved_ws,
        organization=principal.organization or inst.organization_id,
        roles=app_roles,
    )
