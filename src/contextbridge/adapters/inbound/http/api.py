"""Admin REST API, Logto OIDC auth routes, health/readiness probes."""

from __future__ import annotations

import hmac
from dataclasses import asdict, replace
from typing import Any

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from contextbridge.adapters.inbound.http.session import (
    SESSION_COOKIE_NAME,
    DashboardSession,
    InMemoryDashboardSessionManager,
    require_same_origin,
)
from contextbridge.adapters.outbound.logto_oidc import LogtoOidcAdapter
from contextbridge.adapters.outbound.secrets import (
    validate_optional_secret_ref,
    validate_secret_ref,
)
from contextbridge.adapters.outbound.smart_data_models import (
    ETSI_CORE_CONTEXT_V19,
    assert_safe_public_url,
)
from contextbridge.application import ContextBridgeService
from contextbridge.domain import (
    ADMIN_ROLES,
    BUSINESS_CONTACT_URL,
    SCOPE_NGSI_READ,
    SCOPE_SDM_READ,
    BrokerAuthMode,
    BrokerCapabilities,
    BrokerProfile,
    BrokerVendor,
    DeviceEntityMapping,
    DomainError,
    ErrorCode,
    InstallationPermissions,
    IoTAgentCapabilities,
    IoTAgentProfile,
    IoTAgentProtocol,
    Organization,
    OrganizationMember,
    OrgRole,
    Principal,
    WriteApprovalRequest,
    edition_for_tier,
    evaluate_tool_catalog,
    normalize_org_role,
    require_any_role,
)
from contextbridge.infrastructure.telemetry import METRICS
from contextbridge.ports import (
    EventBusPort,
    RepositoryPort,
    SecretStorePort,
)

SUPPORTED_EU_LOCALES = frozenset(
    {
        "bg",
        "cs",
        "da",
        "de",
        "el",
        "en",
        "es",
        "et",
        "fi",
        "fr",
        "ga",
        "hr",
        "hu",
        "it",
        "lt",
        "lv",
        "mt",
        "nl",
        "pl",
        "pt",
        "ro",
        "sk",
        "sl",
        "sv",
    }
)


class CreateBrokerRequest(BaseModel):
    broker_id: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9._-]+$")
    display_name: str = Field(min_length=1, max_length=200)
    vendor: BrokerVendor
    base_url: str = Field(min_length=8, max_length=512)
    allowed_tenants: list[str] = Field(default_factory=list, max_length=50)
    allowed_context_urls: list[str] = Field(
        default_factory=lambda: [ETSI_CORE_CONTEXT_V19], max_length=20
    )
    auth_mode: BrokerAuthMode = BrokerAuthMode.NONE
    secret_ref: str | None = Field(default=None, max_length=256)
    allow_writes: bool = False
    allow_deletes: bool = False
    allow_subscription_writes: bool = False
    allow_temporal: bool = True
    temporal_base_url: str | None = Field(default=None, max_length=512)
    webhook_secret_ref: str | None = Field(default=None, max_length=256)


class UpdateInstallationPermissionsRequest(BaseModel):
    allow_reads: bool | None = None
    allow_temporal_reads: bool | None = None
    allow_subscription_reads: bool | None = None
    allow_webhook_push: bool | None = None
    allow_entity_writes: bool | None = None
    allow_entity_deletes: bool | None = None
    allow_subscription_writes: bool | None = None
    allow_actuation_writes: bool | None = None
    require_write_confirmation: bool | None = None
    require_write_scope: bool | None = None


class UpdateBrokerPermissionsRequest(BaseModel):
    enabled: bool | None = None
    allow_writes: bool | None = None
    allow_deletes: bool | None = None
    allow_subscription_writes: bool | None = None
    allow_temporal: bool | None = None


class UpdateLocaleRequest(BaseModel):
    locale: str = Field(min_length=2, max_length=10)


class ApprovalDecisionRequest(BaseModel):
    decision_note: str | None = Field(default=None, max_length=500)


class CreateIoTAgentRequest(BaseModel):
    agent_id: str = Field(min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9._-]+$")
    display_name: str = Field(min_length=1, max_length=200)
    protocol: IoTAgentProtocol
    base_url: str = Field(min_length=8, max_length=512)
    broker_id: str | None = Field(default=None, max_length=128)
    allowed_tenants: list[str] = Field(default_factory=list, max_length=50)
    auth_mode: BrokerAuthMode = BrokerAuthMode.NONE
    secret_ref: str | None = Field(default=None, max_length=256)
    enabled: bool = True


class CreateDeviceMappingRequest(BaseModel):
    agent_id: str = Field(min_length=1, max_length=128)
    device_id: str = Field(min_length=1, max_length=256)
    entity_id: str = Field(min_length=1, max_length=512)
    broker_id: str | None = Field(default=None, max_length=128)
    entity_type: str | None = Field(default=None, max_length=256)
    asset_id: str | None = Field(default=None, max_length=256)
    parent_entity_id: str | None = Field(default=None, max_length=512)
    location: str | None = Field(default=None, max_length=256)
    metadata: dict[str, Any] = Field(default_factory=dict)


class CreateOrgRequest(BaseModel):
    slug: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9-]+$")
    display_name: str = Field(min_length=1, max_length=200)


class CreateWorkspaceRequest(BaseModel):
    slug: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9-]+$")
    display_name: str = Field(min_length=1, max_length=200)
    environment: str = Field(default="production", pattern=r"^(production|staging|sandbox)$")


class SwitchContextRequest(BaseModel):
    org_id: str = Field(min_length=1, max_length=128)
    installation_id: str = Field(min_length=1, max_length=128)


class UpdateMemberRoleRequest(BaseModel):
    role: str = Field(min_length=1, max_length=32)


class CreateInvitationRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    role: str = Field(default="viewer", max_length=32)


class CreateGroupRequest(BaseModel):
    group_id: str | None = Field(default=None, max_length=128)
    name: str = Field(min_length=1, max_length=128)
    allowed_broker_ids: list[str] = Field(default_factory=list, max_length=50)
    allowed_tenants: list[str] = Field(default_factory=list, max_length=50)


class UpdateAbacRulesRequest(BaseModel):
    rules: list[dict[str, Any]] = Field(default_factory=list, max_length=100)


OIDC_STATE_COOKIE_NAME = "cb_oidc_state"


def _approval_to_dict(req: WriteApprovalRequest) -> dict[str, Any]:
    return {
        "approval_id": req.approval_id,
        "installation_id": req.installation_id,
        "requester_subject": req.requester_subject,
        "broker_id": req.broker_id,
        "tenant": req.tenant,
        "operation_type": req.operation_type,
        "target_id": req.target_id,
        "payload_sha256": req.payload_sha256,
        "summary": req.summary,
        "status": req.status.value,
        "expires_at": req.expires_at.isoformat(),
        "created_at": req.created_at.isoformat(),
        "approver_subject": req.approver_subject,
        "approved_at": req.approved_at.isoformat() if req.approved_at else None,
        "consumed_at": req.consumed_at.isoformat() if req.consumed_at else None,
        "decision_note": req.decision_note,
    }


def _principal_from_session(sess: DashboardSession) -> Principal:
    return Principal(
        subject=sess.subject,
        issuer=sess.issuer,
        client_id="dashboard-ui",
        installation_id=sess.installation_id,
        scopes=frozenset({SCOPE_NGSI_READ, SCOPE_SDM_READ}),
        allowed_tenants=(),
        roles=frozenset(sess.roles),
    )


def create_http_router(
    *,
    service: ContextBridgeService,
    repository: RepositoryPort,
    secret_store: SecretStorePort,
    adapters: dict[BrokerVendor, Any],
    session_manager: InMemoryDashboardSessionManager,
    oidc_adapter: LogtoOidcAdapter | None,
    public_app_url: str,
    mcp_public_url: str,
    allowed_origins: list[str],
    default_installation_id: str,
    allow_local_http_brokers: bool,
    db_health_check: Any | None = None,
    event_bus: EventBusPort | None = None,
) -> APIRouter:
    router = APIRouter()
    is_https = public_app_url.startswith("https://")
    callback_url = f"{public_app_url.rstrip('/')}/api/v1/auth/callback"
    post_logout_url = f"{public_app_url.rstrip('/')}/"

    async def _require_session(request: Request) -> DashboardSession:
        sess = await session_manager.get_session(request)
        if sess is None:
            raise DomainError(
                code=ErrorCode.UNAUTHENTICATED,
                message="Dashboard authentication is required.",
                http_status=401,
            )
        # Roles are copied into the session at login; re-read the membership on every request
        # so a removed or demoted member loses access immediately, not when the session expires.
        org = await repository.get_organization(sess.active_org_id)
        if org is None:
            return sess
        member = await repository.get_organization_member(
            org_id=org.org_id, issuer=sess.issuer, external_subject=sess.subject
        )
        if member is not None and member.status == "active":
            current = (member.role.value,)
            return sess if tuple(sess.roles) == current else replace(sess, roles=current)
        if org.owner_subject == sess.subject:
            return sess
        raise DomainError(
            code=ErrorCode.UNAUTHENTICATED,
            message="Your organization membership has ended; sign in again.",
            http_status=401,
        )

    @router.get("/healthz")
    async def healthz() -> JSONResponse:
        return JSONResponse({"status": "ok"})

    @router.get("/metrics")
    async def prometheus_metrics() -> Response:
        return Response(
            content=METRICS.render_prometheus(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    @router.get("/readyz")
    async def readyz() -> JSONResponse:
        checks: list[dict[str, Any]] = []
        critical_down = False
        if db_health_check is not None:
            ok, detail = await db_health_check()
            checks.append({"name": "database", "critical": True, "ok": ok, "detail": detail})
            if not ok:
                critical_down = True
        else:
            checks.append(
                {"name": "database", "critical": False, "ok": True, "detail": "in-memory mode"}
            )

        return JSONResponse(
            status_code=503 if critical_down else 200,
            content={"status": "unavailable" if critical_down else "ok", "checks": checks},
        )

    @router.get("/api/v1/auth/login")
    async def auth_login() -> Response:
        if oidc_adapter is None:
            return JSONResponse(
                status_code=503,
                content={
                    "error": {
                        "code": "OIDC_NOT_CONFIGURED",
                        "message": "Logto OIDC is not configured on this instance.",
                    }
                },
            )
        auth_url, attempt = await oidc_adapter.create_login_redirect(redirect_uri=callback_url)
        await session_manager.store_pending_attempt(attempt)
        resp = RedirectResponse(url=auth_url, status_code=302)
        # Bind the OIDC state to this browser, so a callback link started by someone else
        # (login CSRF into the attacker's account) is refused.
        resp.set_cookie(
            key=OIDC_STATE_COOKIE_NAME,
            value=attempt.state,
            httponly=True,
            secure=public_app_url.startswith("https://"),
            samesite="lax",
            max_age=600,
            path="/api/v1/auth",
        )
        return resp

    @router.get("/api/v1/auth/callback")
    async def auth_callback(request: Request) -> Response:
        if oidc_adapter is None:
            return JSONResponse(
                status_code=503,
                content={
                    "error": {
                        "code": "OIDC_NOT_CONFIGURED",
                        "message": "Logto OIDC not configured.",
                    }
                },
            )
        err = request.query_params.get("error")
        if err:
            desc = request.query_params.get("error_description") or err
            return JSONResponse(
                status_code=401,
                content={"error": {"code": "OIDC_ERROR", "message": desc}},
            )
        code = request.query_params.get("code")
        state = request.query_params.get("state")
        if not code or not state:
            return JSONResponse(
                status_code=400,
                content={
                    "error": {"code": "VALIDATION_FAILED", "message": "Missing code or state."}
                },
            )
        browser_state = request.cookies.get(OIDC_STATE_COOKIE_NAME, "")
        if not browser_state or not hmac.compare_digest(browser_state, state):
            return JSONResponse(
                status_code=401,
                content={
                    "error": {
                        "code": "UNAUTHENTICATED",
                        "message": "OIDC state does not belong to this browser; sign in again.",
                    }
                },
            )
        attempt = await session_manager.consume_pending_attempt(state)
        if attempt is None:
            return JSONResponse(
                status_code=401,
                content={
                    "error": {
                        "code": "UNAUTHENTICATED",
                        "message": "Invalid or expired OIDC state.",
                    }
                },
            )
        verified = await oidc_adapter.exchange_code(code=code, attempt=attempt)
        default_inst = await repository.get_installation(default_installation_id)
        orgs = await repository.list_organizations_for_user(
            issuer=verified.issuer, external_subject=verified.subject
        )

        if orgs:
            active_org, member = orgs[0]
            workspaces = await repository.list_workspaces(active_org.org_id)
            persisted_ws = await repository.get_default_workspace_for_user(
                issuer=verified.issuer, external_subject=verified.subject
            )
            valid_ws_ids = {w.installation_id for w in workspaces}
            target_ws = (
                persisted_ws
                if persisted_ws and persisted_ws in valid_ws_ids
                else (workspaces[0].installation_id if workspaces else default_installation_id)
            )
            session_roles: tuple[str, ...] = (member.role.value,)
            active_org_id = active_org.org_id
        else:
            # Self-hosted/dev mode: preserve single-installation attachment cleanly
            active_org_id = (
                default_inst.organization_id if default_inst else f"org-{default_installation_id}"
            )
            target_ws = default_installation_id
            if verified.roles:
                session_roles = verified.roles
            elif (
                default_inst is not None
                and default_inst.owner_subject
                and default_inst.owner_subject != verified.subject
            ):
                session_roles = ("viewer",)
            else:
                session_roles = ("admin",)
            if await repository.get_organization(active_org_id) is None:
                default_org_name = (
                    default_inst.display_name if default_inst else "Default Organization"
                )
                default_org_owner = (
                    default_inst.owner_subject
                    if default_inst and default_inst.owner_subject
                    else verified.subject
                )
                await repository.upsert_organization(
                    Organization(
                        org_id=active_org_id,
                        slug=active_org_id.lower(),
                        display_name=default_org_name,
                        owner_subject=default_org_owner,
                        billing_subject_id=verified.subject,
                    )
                )
            # Highest organization role the IdP grants; the membership row is re-read on every
            # request, so approver/operator must not collapse to viewer here.
            if "owner" in session_roles:
                mapped_role = OrgRole.OWNER
            elif any(r in ADMIN_ROLES for r in session_roles):
                mapped_role = OrgRole.ADMIN
            elif "approver" in session_roles:
                mapped_role = OrgRole.APPROVER
            elif "operator" in session_roles:
                mapped_role = OrgRole.OPERATOR
            else:
                mapped_role = OrgRole.VIEWER
            await repository.upsert_organization_member(
                OrganizationMember(
                    org_id=active_org_id,
                    issuer=verified.issuer,
                    external_subject=verified.subject,
                    email=verified.email,
                    display_name=verified.name,
                    role=mapped_role,
                    status="active",
                )
            )

        _, signed_sid = await session_manager.create_session(
            issuer=verified.issuer,
            subject=verified.subject,
            installation_id=target_ws,
            active_org_id=active_org_id,
            email=verified.email,
            display_name=verified.name,
            roles=session_roles,
        )
        resp = RedirectResponse(url="/", status_code=302)
        resp.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=signed_sid,
            httponly=True,
            secure=is_https,
            samesite="lax",
            max_age=3600,
            path="/",
        )
        resp.delete_cookie(OIDC_STATE_COOKIE_NAME, path="/api/v1/auth")
        return resp

    @router.post("/api/v1/auth/logout")
    async def auth_logout(request: Request) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        await session_manager.destroy_session(request)
        logout_url: str | None = None
        if oidc_adapter is not None:
            logout_url = await oidc_adapter.build_logout_url(
                post_logout_redirect_uri=post_logout_url
            )
        resp = JSONResponse({"logged_out": True, "end_session_url": logout_url})
        resp.delete_cookie(SESSION_COOKIE_NAME, path="/")
        return resp

    @router.get("/api/v1/auth/me")
    async def auth_me(request: Request) -> JSONResponse:
        sess = await session_manager.get_session(request)
        if sess is None:
            perms = await service.get_permissions(default_installation_id)
            return JSONResponse(
                status_code=200,
                content={
                    "authenticated": False,
                    "oidc_configured": oidc_adapter is not None,
                    "login_url": "/api/v1/auth/login" if oidc_adapter is not None else None,
                    "read_only_mode": perms.is_read_only,
                    "mcp_endpoint": mcp_public_url,
                },
            )
        perms = await service.get_permissions(sess.installation_id)
        principal = _principal_from_session(sess)
        orgs = await service.list_user_organizations(principal=principal)
        active_org = next((o for o in orgs if o["org_id"] == sess.active_org_id), None)
        _, _, _, _, plan_tier = await service._resolve_org_entitlement(
            installation_id=sess.installation_id,
            issuer=sess.issuer,
            fallback_subject=sess.subject,
        )
        return JSONResponse(
            status_code=200,
            content={
                "authenticated": True,
                "subject": sess.subject,
                "issuer": sess.issuer,
                "installation_id": sess.installation_id,
                "active_org_id": sess.active_org_id,
                "org_name": active_org["display_name"] if active_org else None,
                "plan_tier": plan_tier.value,
                "edition": edition_for_tier(plan_tier).value,
                "upgrade_url": BUSINESS_CONTACT_URL,
                "orgs": orgs,
                "locale": sess.locale,
                "email": sess.email,
                "display_name": sess.display_name,
                "roles": list(sess.roles),
                "read_only_mode": perms.is_read_only,
                "writes_enabled": not perms.is_read_only,
                "permissions": asdict(perms),
                "mcp_endpoint": mcp_public_url,
            },
        )

    @router.post("/api/v1/settings/locale")
    async def set_locale(request: Request, body: UpdateLocaleRequest) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        tag = body.locale.strip().lower().split("-")[0]
        if tag not in SUPPORTED_EU_LOCALES:
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message=f"Unsupported EU BCP 47 language tag '{body.locale}'.",
                http_status=400,
            )
        await session_manager.update_locale(sess.session_id, tag)
        return JSONResponse({"locale": tag})

    @router.get("/api/v1/connections")
    async def list_connections(request: Request) -> JSONResponse:
        sess = await _require_session(request)
        principal = _principal_from_session(sess)
        brokers = await service.list_brokers(principal=principal)
        return JSONResponse(
            {
                "connections": [
                    {
                        "broker_id": b.broker_id,
                        "display_name": b.display_name,
                        "vendor": b.vendor.value,
                        "base_url": b.base_url,
                        "allowed_tenants": list(b.allowed_tenants),
                        "allowed_context_urls": list(b.allowed_context_urls),
                        "auth_mode": b.auth_mode.value,
                        "has_secret_ref": bool(b.secret_ref),
                        "allow_writes": b.allow_writes,
                        "allow_deletes": b.allow_deletes,
                        "allow_subscription_writes": b.allow_subscription_writes,
                        "allow_temporal": b.allow_temporal,
                        "temporal_base_url": b.temporal_base_url,
                        "has_webhook_secret_ref": bool(b.webhook_secret_ref),
                        "enabled": b.enabled,
                        "version": b.version,
                        "last_probed_at": b.last_probed_at.isoformat()
                        if b.last_probed_at
                        else None,
                        "last_probe_ok": b.last_probe_ok,
                        "capabilities": {
                            k: (v.value if hasattr(v, "value") else v)
                            for k, v in asdict(b.capabilities).items()
                        },
                    }
                    for b in brokers
                ]
            }
        )

    @router.post("/api/v1/connections")
    async def create_connection(request: Request, body: CreateBrokerRequest) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        require_any_role(
            _principal_from_session(sess), ADMIN_ROLES, action_label="register broker connections"
        )
        assert_safe_public_url(body.base_url, allow_http_local=allow_local_http_brokers)
        clean_temporal_url = (
            body.temporal_base_url.strip().rstrip("/")
            if body.temporal_base_url and body.temporal_base_url.strip()
            else None
        )
        if clean_temporal_url is not None:
            assert_safe_public_url(clean_temporal_url, allow_http_local=allow_local_http_brokers)
        for ctx_url in body.allowed_context_urls:
            assert_safe_public_url(ctx_url, allow_http_local=False)
        clean_secret_ref = validate_secret_ref(body.secret_ref, body.auth_mode)
        clean_webhook_secret_ref = validate_optional_secret_ref(body.webhook_secret_ref)

        async with repository.quota_lock(f"brokers:{sess.installation_id}"):
            existing_broker = await repository.get_broker(sess.installation_id, body.broker_id)
            if existing_broker is None:
                existing_brokers = await repository.list_brokers(sess.installation_id)
                _, _, _, _, tier = await service._resolve_org_entitlement(
                    installation_id=sess.installation_id,
                    issuer=sess.issuer,
                    fallback_subject=sess.subject,
                )
                service._enforce_quota(tier, "brokers", len(existing_brokers))

            spec_level = "NGSI-v2" if body.vendor == BrokerVendor.ORION_V2 else "NGSI-LD"
            profile = BrokerProfile(
                broker_id=body.broker_id,
                installation_id=sess.installation_id,
                display_name=body.display_name,
                vendor=body.vendor,
                base_url=body.base_url.rstrip("/"),
                allowed_tenants=tuple(body.allowed_tenants),
                allowed_context_urls=tuple(body.allowed_context_urls),
                auth_mode=body.auth_mode,
                secret_ref=clean_secret_ref,
                allow_writes=body.allow_writes,
                allow_deletes=body.allow_deletes,
                allow_subscription_writes=body.allow_subscription_writes,
                allow_temporal=body.allow_temporal,
                temporal_base_url=clean_temporal_url,
                webhook_secret_ref=clean_webhook_secret_ref,
                enabled=True,
                capabilities=BrokerCapabilities(spec_level=spec_level),
            )
            saved = await repository.upsert_broker(profile)
        return JSONResponse(
            status_code=201,
            content={
                "broker_id": saved.broker_id,
                "display_name": saved.display_name,
                "vendor": saved.vendor.value,
                "base_url": saved.base_url,
                "allow_writes": saved.allow_writes,
                "allow_deletes": saved.allow_deletes,
                "allow_subscription_writes": saved.allow_subscription_writes,
                "allow_temporal": saved.allow_temporal,
                "temporal_base_url": saved.temporal_base_url,
            },
        )

    @router.patch("/api/v1/connections/{broker_id}/permissions")
    async def update_broker_permissions(
        request: Request, broker_id: str, body: UpdateBrokerPermissionsRequest
    ) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        principal = _principal_from_session(sess)
        saved = await service.update_broker_permissions(
            principal=principal,
            broker_id=broker_id,
            enabled=body.enabled,
            allow_writes=body.allow_writes,
            allow_deletes=body.allow_deletes,
            allow_subscription_writes=body.allow_subscription_writes,
            allow_temporal=body.allow_temporal,
        )
        return JSONResponse(
            {
                "broker_id": saved.broker_id,
                "enabled": saved.enabled,
                "allow_writes": saved.allow_writes,
                "allow_deletes": saved.allow_deletes,
                "allow_subscription_writes": saved.allow_subscription_writes,
                "allow_temporal": saved.allow_temporal,
            }
        )

    @router.post("/api/v1/connections/{broker_id}/test")
    async def test_connection(request: Request, broker_id: str) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        principal = _principal_from_session(sess)
        broker, caps = await service.get_broker_capabilities(
            principal=principal,
            broker_id=broker_id,
            refresh=True,
        )
        return JSONResponse(
            {
                "broker_id": broker.broker_id,
                "vendor": broker.vendor.value,
                "version": broker.version,
                "last_probe_ok": broker.last_probe_ok,
                "last_probed_at": broker.last_probed_at.isoformat()
                if broker.last_probed_at
                else None,
                "capabilities": {
                    k: (v.value if hasattr(v, "value") else v) for k, v in asdict(caps).items()
                },
            }
        )

    @router.get("/api/v1/permissions")
    async def get_installation_permissions(request: Request) -> JSONResponse:
        sess = await _require_session(request)
        perms = await service.get_permissions(sess.installation_id)
        return JSONResponse(
            {
                "installation_id": sess.installation_id,
                "read_only_mode": perms.is_read_only,
                "permissions": asdict(perms),
            }
        )

    @router.patch("/api/v1/permissions")
    async def update_installation_permissions(
        request: Request, body: UpdateInstallationPermissionsRequest
    ) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        principal = _principal_from_session(sess)
        cur = await service.get_permissions(sess.installation_id)
        updated = InstallationPermissions(
            allow_reads=cur.allow_reads if body.allow_reads is None else body.allow_reads,
            allow_temporal_reads=(
                cur.allow_temporal_reads
                if body.allow_temporal_reads is None
                else body.allow_temporal_reads
            ),
            allow_subscription_reads=(
                cur.allow_subscription_reads
                if body.allow_subscription_reads is None
                else body.allow_subscription_reads
            ),
            allow_webhook_push=(
                cur.allow_webhook_push
                if body.allow_webhook_push is None
                else body.allow_webhook_push
            ),
            allow_entity_writes=(
                cur.allow_entity_writes
                if body.allow_entity_writes is None
                else body.allow_entity_writes
            ),
            allow_entity_deletes=(
                cur.allow_entity_deletes
                if body.allow_entity_deletes is None
                else body.allow_entity_deletes
            ),
            allow_subscription_writes=(
                cur.allow_subscription_writes
                if body.allow_subscription_writes is None
                else body.allow_subscription_writes
            ),
            allow_actuation_writes=(
                cur.allow_actuation_writes
                if body.allow_actuation_writes is None
                else body.allow_actuation_writes
            ),
            require_write_confirmation=(
                cur.require_write_confirmation
                if body.require_write_confirmation is None
                else body.require_write_confirmation
            ),
            require_write_scope=(
                cur.require_write_scope
                if body.require_write_scope is None
                else body.require_write_scope
            ),
        )
        saved = await service.update_installation_permissions(
            principal=principal, permissions=updated
        )
        return JSONResponse(
            {
                "installation_id": sess.installation_id,
                "read_only_mode": saved.is_read_only,
                "permissions": asdict(saved),
            }
        )

    @router.get("/api/v1/tools")
    async def list_tools_catalog(request: Request) -> JSONResponse:
        sess = await _require_session(request)
        perms = await service.get_permissions(sess.installation_id)
        return JSONResponse(
            {
                "read_only_mode": perms.is_read_only,
                "writes_enabled": not perms.is_read_only,
                "permissions": asdict(perms),
                "mcp_endpoint": mcp_public_url,
                "tools": evaluate_tool_catalog(perms),
            }
        )

    @router.get("/api/v1/usage")
    async def get_usage_summary(request: Request) -> JSONResponse:
        sess = await _require_session(request)
        summary = await repository.get_usage_summary(subject_id=sess.subject)
        return JSONResponse(
            {
                "subject": sess.subject,
                "unit": "tool_call",
                "pending_count": summary["pending_count"],
                "sent_count": summary["sent_count"],
                "total_quantity": summary["total_quantity"],
            }
        )

    @router.get("/api/v1/audit")
    async def list_audit(request: Request, limit: int = 50) -> JSONResponse:
        sess = await _require_session(request)
        events = await repository.list_audit_events(sess.installation_id, limit=limit)
        return JSONResponse(
            {
                "events": [
                    {
                        "occurred_at": e.occurred_at.isoformat(),
                        "subject": e.subject,
                        "client_id": e.client_id,
                        "action": e.action,
                        "broker_id": e.broker_id,
                        "tenant": e.tenant,
                        "decision": e.decision,
                        "error_code": e.error_code,
                        "latency_ms": e.latency_ms,
                    }
                    for e in events
                ]
            }
        )

    @router.get("/api/v1/events")
    async def list_events(
        request: Request,
        broker_id: str | None = None,
        limit: int = 20,
    ) -> JSONResponse:
        sess = await _require_session(request)
        principal = _principal_from_session(sess)
        events = await service.list_broker_events(
            principal=principal,
            broker_id=broker_id,
            limit=limit,
        )
        return JSONResponse(
            {
                "events": [
                    {
                        "event_id": ev.event_id,
                        "broker_id": ev.broker_id,
                        "tenant": ev.tenant,
                        "subscription_id": ev.subscription_id,
                        "notified_at": ev.notified_at.isoformat(),
                        "received_at": ev.received_at.isoformat(),
                        "entity_ids": list(ev.entity_ids),
                        "entity_types": list(ev.entity_types),
                    }
                    for ev in events
                ]
            }
        )

    @router.get("/api/v1/events/dead-letter")
    async def list_dead_letter_events(request: Request, limit: int = 50) -> JSONResponse:
        sess = await _require_session(request)
        if event_bus is None:
            return JSONResponse({"dead_letters": []})
        principal = _principal_from_session(sess)
        bounded_limit = max(1, min(limit, 100))
        items = await event_bus.list_dead_letters(
            sess.installation_id,
            allowed_tenants=principal.allowed_tenants,
            limit=bounded_limit,
        )
        return JSONResponse(
            {
                "dead_letters": [
                    {
                        "event_id": item.event_id,
                        "seq_id": item.seq_id,
                        "topic": item.topic,
                        "tenant": item.tenant,
                        "error_message": item.error_message,
                        "attempt_count": item.attempt_count,
                        "failed_at": item.failed_at.isoformat(),
                        "replayed_at": item.replayed_at.isoformat() if item.replayed_at else None,
                    }
                    for item in items
                ]
            }
        )

    @router.post("/api/v1/events/dead-letter/{event_id}/replay")
    async def replay_dead_letter_event(request: Request, event_id: str) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        principal = _principal_from_session(sess)
        require_any_role(principal, ADMIN_ROLES, action_label="replay dead-letter events")
        if event_bus is None:
            raise DomainError(
                code=ErrorCode.NOT_FOUND,
                message="Event bus is not configured.",
                http_status=404,
            )
        replayed = await event_bus.replay_dead_letter(
            sess.installation_id,
            event_id=event_id,
            allowed_tenants=principal.allowed_tenants,
        )
        if not replayed:
            raise DomainError(
                code=ErrorCode.NOT_FOUND,
                message=f"Dead-letter event '{event_id}' not found.",
                http_status=404,
            )
        return JSONResponse({"replayed": True, "event_id": event_id})

    @router.get("/api/v1/approvals")
    async def list_approvals(request: Request, limit: int = 50) -> JSONResponse:
        sess = await _require_session(request)
        principal = _principal_from_session(sess)
        items = await service.list_write_approvals(principal=principal, limit=limit)
        return JSONResponse({"approvals": [_approval_to_dict(a) for a in items]})

    @router.post("/api/v1/approvals/{approval_id}/approve")
    async def approve_write_request(
        request: Request,
        approval_id: str,
        body: ApprovalDecisionRequest | None = None,
    ) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        principal = _principal_from_session(sess)
        updated = await service.decide_write_approval(
            principal=principal,
            approval_id=approval_id,
            approve=True,
            decision_note=body.decision_note if body else None,
        )
        return JSONResponse({"approval": _approval_to_dict(updated)})

    @router.post("/api/v1/approvals/{approval_id}/reject")
    async def reject_write_request(
        request: Request,
        approval_id: str,
        body: ApprovalDecisionRequest | None = None,
    ) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        principal = _principal_from_session(sess)
        updated = await service.decide_write_approval(
            principal=principal,
            approval_id=approval_id,
            approve=False,
            decision_note=body.decision_note if body else None,
        )
        return JSONResponse({"approval": _approval_to_dict(updated)})

    @router.get("/api/v1/iot-agents")
    async def list_iot_agents(request: Request) -> JSONResponse:
        sess = await _require_session(request)
        principal = _principal_from_session(sess)
        agents = await service.list_iot_agents(principal=principal)
        return JSONResponse(
            {
                "iot_agents": [
                    {
                        "agent_id": a.agent_id,
                        "display_name": a.display_name,
                        "protocol": a.protocol.value,
                        "base_url": a.base_url,
                        "broker_id": a.broker_id,
                        "allowed_tenants": list(a.allowed_tenants),
                        "auth_mode": a.auth_mode.value,
                        "has_secret_ref": bool(a.secret_ref),
                        "enabled": a.enabled,
                        "version": a.version,
                        "last_probed_at": a.last_probed_at.isoformat()
                        if a.last_probed_at
                        else None,
                        "last_probe_ok": a.last_probe_ok,
                        "capabilities": {
                            k: (v.value if hasattr(v, "value") else v)
                            for k, v in asdict(a.capabilities).items()
                        },
                    }
                    for a in agents
                ]
            }
        )

    @router.post("/api/v1/iot-agents")
    async def create_iot_agent(request: Request, body: CreateIoTAgentRequest) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        require_any_role(
            _principal_from_session(sess), ADMIN_ROLES, action_label="register IoT Agents"
        )
        assert_safe_public_url(body.base_url, allow_http_local=allow_local_http_brokers)
        clean_secret_ref = validate_secret_ref(body.secret_ref, body.auth_mode)
        async with repository.quota_lock(f"iot_agents:{sess.installation_id}"):
            existing_agent = await repository.get_iot_agent(sess.installation_id, body.agent_id)
            if existing_agent is None:
                existing_agents = await repository.list_iot_agents(sess.installation_id)
                _, _, _, _, tier = await service._resolve_org_entitlement(
                    installation_id=sess.installation_id,
                    issuer=sess.issuer,
                    fallback_subject=sess.subject,
                )
                service._enforce_quota(tier, "iot_agents", len(existing_agents))

            profile = IoTAgentProfile(
                agent_id=body.agent_id,
                installation_id=sess.installation_id,
                display_name=body.display_name,
                protocol=body.protocol,
                base_url=body.base_url.rstrip("/"),
                broker_id=body.broker_id,
                allowed_tenants=tuple(body.allowed_tenants),
                auth_mode=body.auth_mode,
                secret_ref=clean_secret_ref,
                enabled=body.enabled,
                capabilities=IoTAgentCapabilities(),
            )
            saved = await repository.upsert_iot_agent(profile)
        return JSONResponse(
            status_code=201,
            content={
                "agent_id": saved.agent_id,
                "display_name": saved.display_name,
                "protocol": saved.protocol.value,
                "base_url": saved.base_url,
                "broker_id": saved.broker_id,
                "enabled": saved.enabled,
            },
        )

    @router.post("/api/v1/iot-agents/{agent_id}/probe")
    async def probe_iot_agent_route(request: Request, agent_id: str) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        principal = _principal_from_session(sess)
        require_any_role(principal, ADMIN_ROLES, action_label="probe IoT Agents")
        saved, about = await service.probe_iot_agent(principal=principal, agent_id=agent_id)
        return JSONResponse(
            {
                "agent_id": saved.agent_id,
                "probe_ok": saved.last_probe_ok,
                "version": saved.version,
                "about": about,
                "capabilities": {
                    k: (v.value if hasattr(v, "value") else v)
                    for k, v in asdict(saved.capabilities).items()
                },
            }
        )

    @router.get("/api/v1/device-mappings")
    async def list_device_mappings_route(
        request: Request,
        agent_id: str | None = None,
        asset_id: str | None = None,
        entity_id: str | None = None,
        limit: int = 100,
    ) -> JSONResponse:
        sess = await _require_session(request)
        principal = _principal_from_session(sess)
        items = await service.list_device_mappings(
            principal=principal,
            agent_id=agent_id,
            asset_id=asset_id,
            entity_id=entity_id,
            limit=limit,
        )
        return JSONResponse({"mappings": [asdict(m) for m in items]})

    @router.post("/api/v1/device-mappings")
    async def create_device_mapping_route(
        request: Request, body: CreateDeviceMappingRequest
    ) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        principal = _principal_from_session(sess)
        saved = await service.upsert_device_mapping(
            principal=principal,
            mapping=DeviceEntityMapping(
                installation_id=sess.installation_id,
                agent_id=body.agent_id,
                device_id=body.device_id,
                broker_id=body.broker_id,
                entity_id=body.entity_id,
                entity_type=body.entity_type,
                asset_id=body.asset_id,
                parent_entity_id=body.parent_entity_id,
                location=body.location,
                metadata=body.metadata,
            ),
        )
        return JSONResponse(status_code=201, content={"mapping": asdict(saved)})

    @router.post("/api/v1/session/switch-context")
    async def switch_session_context(request: Request, body: SwitchContextRequest) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        member = await repository.get_organization_member(
            org_id=body.org_id, issuer=sess.issuer, external_subject=sess.subject
        )
        if member is None or member.status != "active":
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message="You are not an active member of this organization.",
                http_status=403,
            )
        inst = await repository.get_installation(body.installation_id)
        if inst is None or inst.organization_id != body.org_id:
            raise DomainError(
                code=ErrorCode.FORBIDDEN,
                message="Workspace does not belong to the requested organization.",
                http_status=403,
            )
        new_roles = (member.role.value,)
        updated = await session_manager.update_context(
            sess.session_id,
            active_org_id=body.org_id,
            installation_id=body.installation_id,
            roles=new_roles,
        )
        await repository.set_default_workspace_for_user(
            issuer=sess.issuer,
            external_subject=sess.subject,
            installation_id=body.installation_id,
        )
        return JSONResponse(
            {
                "active_org_id": updated.active_org_id if updated else body.org_id,
                "installation_id": updated.installation_id if updated else body.installation_id,
                "roles": list(new_roles),
            }
        )

    @router.get("/api/v1/orgs")
    async def list_orgs(request: Request) -> JSONResponse:
        sess = await _require_session(request)
        orgs = await service.list_user_organizations(principal=_principal_from_session(sess))
        return JSONResponse({"organizations": orgs})

    @router.post("/api/v1/orgs")
    async def create_org_route(request: Request, body: CreateOrgRequest) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        org, ws = await service.create_organization(
            principal=_principal_from_session(sess),
            slug=body.slug,
            display_name=body.display_name,
        )
        return JSONResponse(
            status_code=201,
            content={
                "org_id": org.org_id,
                "slug": org.slug,
                "display_name": org.display_name,
                "default_workspace": {
                    "installation_id": ws.installation_id,
                    "slug": ws.slug,
                    "display_name": ws.display_name,
                    "environment": ws.environment,
                },
            },
        )

    @router.get("/api/v1/orgs/{org_id}/workspaces")
    async def list_workspaces_route(request: Request, org_id: str) -> JSONResponse:
        sess = await _require_session(request)
        items = await service.list_workspaces(
            principal=_principal_from_session(sess), org_id=org_id
        )
        return JSONResponse(
            {
                "workspaces": [
                    {
                        "installation_id": w.installation_id,
                        "slug": w.slug,
                        "display_name": w.display_name,
                        "environment": w.environment,
                        "marketplace_enforced": w.marketplace_enforced,
                    }
                    for w in items
                ]
            }
        )

    @router.post("/api/v1/orgs/{org_id}/workspaces")
    async def create_workspace_route(
        request: Request, org_id: str, body: CreateWorkspaceRequest
    ) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        ws = await service.create_workspace(
            principal=_principal_from_session(sess),
            org_id=org_id,
            slug=body.slug,
            display_name=body.display_name,
            environment=body.environment,
        )
        return JSONResponse(
            status_code=201,
            content={
                "installation_id": ws.installation_id,
                "slug": ws.slug,
                "display_name": ws.display_name,
                "environment": ws.environment,
            },
        )

    @router.get("/api/v1/orgs/{org_id}/members")
    async def list_members_route(request: Request, org_id: str) -> JSONResponse:
        sess = await _require_session(request)
        items = await service.list_members(principal=_principal_from_session(sess), org_id=org_id)
        return JSONResponse(
            {
                "members": [
                    {
                        "external_subject": m.external_subject,
                        "email": m.email,
                        "display_name": m.display_name,
                        "role": m.role.value,
                        "status": m.status,
                        "joined_at": m.joined_at.isoformat() if m.joined_at else None,
                    }
                    for m in items
                ]
            }
        )

    @router.patch("/api/v1/orgs/{org_id}/members/{member_subject}")
    async def update_member_role_route(
        request: Request,
        org_id: str,
        member_subject: str,
        body: UpdateMemberRoleRequest,
    ) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        try:
            target_role = normalize_org_role(body.role)
        except ValueError as exc:
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message=str(exc),
                http_status=400,
            ) from exc
        updated = await service.update_member_role(
            principal=_principal_from_session(sess),
            org_id=org_id,
            external_subject=member_subject,
            role=target_role,
        )
        return JSONResponse(
            {"external_subject": updated.external_subject, "role": updated.role.value}
        )

    @router.delete("/api/v1/orgs/{org_id}/members/{member_subject}")
    async def remove_member_route(
        request: Request, org_id: str, member_subject: str
    ) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        await service.remove_member(
            principal=_principal_from_session(sess),
            org_id=org_id,
            external_subject=member_subject,
        )
        return JSONResponse({"removed": True})

    @router.get("/api/v1/orgs/{org_id}/invitations")
    async def list_invitations_route(request: Request, org_id: str) -> JSONResponse:
        sess = await _require_session(request)
        items = await service.list_invitations(
            principal=_principal_from_session(sess), org_id=org_id
        )
        return JSONResponse(
            {
                "invitations": [
                    {
                        "invite_id": i.invite_id,
                        "email": i.email,
                        "role": i.role.value,
                        "status": i.status,
                        "expires_at": i.expires_at.isoformat() if i.expires_at else None,
                        "created_at": i.created_at.isoformat() if i.created_at else None,
                    }
                    for i in items
                ]
            }
        )

    @router.post("/api/v1/orgs/{org_id}/invitations")
    async def create_invitation_route(
        request: Request, org_id: str, body: CreateInvitationRequest
    ) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        try:
            target_role = normalize_org_role(body.role)
        except ValueError as exc:
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message=str(exc),
                http_status=400,
            ) from exc
        inv, raw_token = await service.create_invitation(
            principal=_principal_from_session(sess),
            org_id=org_id,
            email=body.email,
            role=target_role,
        )
        return JSONResponse(
            status_code=201,
            content={
                "invite_id": inv.invite_id,
                "email": inv.email,
                "role": inv.role.value,
                "invite_token": raw_token,
                "invite_url": f"{public_app_url.rstrip('/')}/invite/{raw_token}",
                "expires_at": inv.expires_at.isoformat() if inv.expires_at else None,
            },
        )

    @router.delete("/api/v1/orgs/{org_id}/invitations/{invite_id}")
    async def revoke_invitation_route(
        request: Request, org_id: str, invite_id: str
    ) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        await service.revoke_invitation(
            principal=_principal_from_session(sess),
            org_id=org_id,
            invite_id=invite_id,
        )
        return JSONResponse({"revoked": True})

    @router.post("/api/v1/invitations/{token}/accept")
    async def accept_invitation_route(request: Request, token: str) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        member = await service.accept_invitation(
            issuer=sess.issuer,
            subject=sess.subject,
            email=sess.email,
            display_name=sess.display_name,
            raw_token=token,
        )
        return JSONResponse(
            {
                "accepted": True,
                "org_id": member.org_id,
                "role": member.role.value,
            }
        )

    @router.get("/api/v1/orgs/{org_id}/groups")
    async def list_groups_route(request: Request, org_id: str) -> JSONResponse:
        sess = await _require_session(request)
        groups = await service.list_groups(principal=_principal_from_session(sess), org_id=org_id)
        return JSONResponse(
            {
                "groups": [
                    {
                        "group_id": g.group_id,
                        "name": g.name,
                        "allowed_broker_ids": list(g.allowed_broker_ids),
                        "allowed_tenants": list(g.allowed_tenants),
                    }
                    for g in groups
                ]
            }
        )

    @router.post("/api/v1/orgs/{org_id}/groups")
    async def upsert_group_route(
        request: Request, org_id: str, body: CreateGroupRequest
    ) -> JSONResponse:
        require_same_origin(request, allowed_origins)
        sess = await _require_session(request)
        saved = await service.upsert_group(
            principal=_principal_from_session(sess),
            org_id=org_id,
            group_id=body.group_id,
            name=body.name,
            allowed_broker_ids=tuple(body.allowed_broker_ids),
            allowed_tenants=tuple(body.allowed_tenants),
        )
        return JSONResponse(
            status_code=201,
            content={
                "group_id": saved.group_id,
                "name": saved.name,
                "allowed_broker_ids": list(saved.allowed_broker_ids),
                "allowed_tenants": list(saved.allowed_tenants),
            },
        )

    @router.get("/api/v1/billing/summary")
    async def billing_summary_route(request: Request, org_id: str | None = None) -> JSONResponse:
        sess = await _require_session(request)
        summary = await service.get_billing_summary(
            principal=_principal_from_session(sess), org_id=org_id
        )
        return JSONResponse(summary)

    return router
