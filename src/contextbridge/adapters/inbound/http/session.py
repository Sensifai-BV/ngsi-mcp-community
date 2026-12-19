"""Server-side dashboard session store & CSRF/cookie helpers (never exposes tokens to JS)."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from fastapi import Request
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from contextbridge.adapters.outbound.logto_oidc import PendingAuthAttempt
from contextbridge.adapters.outbound.postgres.models import (
    DashboardSessionRow,
    OidcPendingAttemptRow,
)
from contextbridge.domain import DomainError, ErrorCode

SESSION_COOKIE_NAME = "cb_session"


@dataclass
class DashboardSession:
    """Server-side authenticated dashboard user session."""

    session_id: str
    issuer: str
    subject: str
    installation_id: str
    locale: str
    email: str | None
    display_name: str | None
    roles: tuple[str, ...]
    expires_at: datetime
    active_org_id: str = "org-default"


class DashboardSessionManager:
    """Signed-cookie + durable PostgreSQL (or in-memory fallback) session & OIDC state manager."""

    def __init__(
        self,
        *,
        session_secret: str,
        ttl_seconds: int = 3600,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
    ) -> None:
        self._secret = session_secret.encode("utf-8")
        self._ttl = timedelta(seconds=ttl_seconds)
        self._sf = session_factory
        self._pending: dict[str, tuple[PendingAuthAttempt, datetime]] = {}
        self._sessions: dict[str, DashboardSession] = {}

    def _sign(self, value: str) -> str:
        sig = hmac.new(self._secret, value.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{value}.{sig}"

    def _unsign(self, cookie_val: str | None) -> str | None:
        if not cookie_val or "." not in cookie_val:
            return None
        value, sig = cookie_val.rsplit(".", 1)
        expected = hmac.new(self._secret, value.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        return value

    async def store_pending_attempt(self, attempt: PendingAuthAttempt) -> None:
        now = datetime.now(UTC)
        exp = now + timedelta(minutes=10)
        if self._sf is not None:
            async with self._sf() as db:
                await db.execute(
                    delete(OidcPendingAttemptRow).where(OidcPendingAttemptRow.expires_at < now)
                )
                db.add(
                    OidcPendingAttemptRow(
                        state=attempt.state,
                        nonce=attempt.nonce,
                        code_verifier=attempt.code_verifier,
                        redirect_uri=attempt.redirect_uri,
                        expires_at=exp,
                    )
                )
                await db.commit()
            return
        expired = [k for k, (_, item_exp) in self._pending.items() if item_exp < now]
        for k in expired:
            del self._pending[k]
        self._pending[attempt.state] = (attempt, exp)

    async def consume_pending_attempt(self, state: str) -> PendingAuthAttempt | None:
        now = datetime.now(UTC)
        if self._sf is not None:
            async with self._sf() as db:
                row = (
                    await db.execute(
                        select(OidcPendingAttemptRow)
                        .where(OidcPendingAttemptRow.state == state)
                        .with_for_update()
                    )
                ).scalar_one_or_none()
                if row is None:
                    return None
                exp = (
                    row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=UTC)
                )
                attempt = PendingAuthAttempt(
                    state=row.state,
                    nonce=row.nonce,
                    code_verifier=row.code_verifier,
                    redirect_uri=row.redirect_uri,
                )
                await db.delete(row)
                await db.commit()
                if now > exp:
                    return None
                return attempt
        entry = self._pending.pop(state, None)
        if entry is None:
            return None
        attempt, exp = entry
        if now > exp:
            return None
        return attempt

    async def create_session(
        self,
        *,
        issuer: str,
        subject: str,
        installation_id: str,
        active_org_id: str | None = None,
        email: str | None = None,
        display_name: str | None = None,
        roles: tuple[str, ...] = ("admin",),
        locale: str = "en",
    ) -> tuple[DashboardSession, str]:
        sid = secrets.token_urlsafe(32)
        expires_at = datetime.now(UTC) + self._ttl
        resolved_org_id = active_org_id or f"org-{installation_id}"
        sess = DashboardSession(
            session_id=sid,
            issuer=issuer,
            subject=subject,
            installation_id=installation_id,
            locale=locale,
            email=email,
            display_name=display_name,
            roles=roles,
            expires_at=expires_at,
            active_org_id=resolved_org_id,
        )
        if self._sf is not None:
            async with self._sf() as db:
                db.add(
                    DashboardSessionRow(
                        session_id=sid,
                        issuer=issuer,
                        subject=subject,
                        installation_id=installation_id,
                        active_org_id=resolved_org_id,
                        locale=locale,
                        email=email,
                        display_name=display_name,
                        roles=list(roles),
                        access_token=None,
                        expires_at=expires_at,
                    )
                )
                await db.commit()
        else:
            self._sessions[sid] = sess
        return sess, self._sign(sid)

    async def get_session(self, request: Request) -> DashboardSession | None:
        raw_cookie = request.cookies.get(SESSION_COOKIE_NAME)
        sid = self._unsign(raw_cookie)
        if not sid:
            return None
        now = datetime.now(UTC)
        if self._sf is not None:
            async with self._sf() as db:
                row = await db.get(DashboardSessionRow, sid)
                if row is None:
                    return None
                exp = (
                    row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=UTC)
                )
                if now > exp:
                    await db.delete(row)
                    await db.commit()
                    return None
                return DashboardSession(
                    session_id=row.session_id,
                    issuer=row.issuer,
                    subject=row.subject,
                    installation_id=row.installation_id,
                    locale=row.locale,
                    email=row.email,
                    display_name=row.display_name,
                    roles=tuple(str(r) for r in (row.roles or ())),
                    expires_at=exp,
                    active_org_id=row.active_org_id or f"org-{row.installation_id}",
                )
        sess = self._sessions.get(sid)
        if sess is None:
            return None
        if now > sess.expires_at:
            self._sessions.pop(sid, None)
            return None
        return sess

    async def update_locale(self, session_id: str, locale: str) -> DashboardSession | None:
        if self._sf is not None:
            async with self._sf() as db:
                row = await db.get(DashboardSessionRow, session_id)
                if row is None:
                    return None
                row.locale = locale
                await db.commit()
                exp = (
                    row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=UTC)
                )
                return DashboardSession(
                    session_id=row.session_id,
                    issuer=row.issuer,
                    subject=row.subject,
                    installation_id=row.installation_id,
                    locale=row.locale,
                    email=row.email,
                    display_name=row.display_name,
                    roles=tuple(str(r) for r in (row.roles or ())),
                    expires_at=exp,
                    active_org_id=row.active_org_id or f"org-{row.installation_id}",
                )
        sess = self._sessions.get(session_id)
        if sess is None:
            return None
        sess.locale = locale
        return sess

    async def update_context(
        self,
        session_id: str,
        *,
        active_org_id: str,
        installation_id: str,
        roles: tuple[str, ...],
    ) -> DashboardSession | None:
        if self._sf is not None:
            async with self._sf() as db:
                row = await db.get(DashboardSessionRow, session_id)
                if row is None:
                    return None
                row.active_org_id = active_org_id
                row.installation_id = installation_id
                row.roles = list(roles)
                await db.commit()
                exp = (
                    row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=UTC)
                )
                return DashboardSession(
                    session_id=row.session_id,
                    issuer=row.issuer,
                    subject=row.subject,
                    installation_id=row.installation_id,
                    locale=row.locale,
                    email=row.email,
                    display_name=row.display_name,
                    roles=tuple(str(r) for r in (row.roles or ())),
                    expires_at=exp,
                    active_org_id=row.active_org_id or active_org_id,
                )
        sess = self._sessions.get(session_id)
        if sess is None:
            return None
        sess.active_org_id = active_org_id
        sess.installation_id = installation_id
        sess.roles = roles
        return sess

    async def destroy_session(self, request: Request) -> None:
        raw_cookie = request.cookies.get(SESSION_COOKIE_NAME)
        sid = self._unsign(raw_cookie)
        if not sid:
            return
        if self._sf is not None:
            async with self._sf() as db:
                await db.execute(
                    delete(DashboardSessionRow).where(DashboardSessionRow.session_id == sid)
                )
                await db.commit()
        else:
            self._sessions.pop(sid, None)


InMemoryDashboardSessionManager = DashboardSessionManager


def require_same_origin(request: Request, allowed_origins: list[str]) -> None:
    """Enforce Origin/Referer allowlist on cookie-authenticated state-changing routes."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    origin = request.headers.get("origin")
    if not origin:
        referer = request.headers.get("referer")
        if referer:
            parts = referer.split("/")
            if len(parts) >= 3:
                origin = f"{parts[0]}//{parts[2]}"
    if not origin or origin not in allowed_origins:
        raise DomainError(
            code=ErrorCode.FORBIDDEN,
            message="Cross-origin state-changing request refused.",
            http_status=403,
        )
