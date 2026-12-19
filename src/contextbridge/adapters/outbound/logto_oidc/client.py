"""Logto OIDC adapter for browser dashboard authentication (Authorization Code + PKCE S256)."""

from __future__ import annotations

import base64
import hashlib
import secrets
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

from contextbridge.domain import DomainError, ErrorCode
from contextbridge.infrastructure.jwks import AsyncJwksKeyResolver


@dataclass(frozen=True)
class OidcMetadata:
    """Discovered OIDC provider configuration."""

    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    userinfo_endpoint: str | None
    jwks_uri: str
    end_session_endpoint: str | None


@dataclass(frozen=True)
class PendingAuthAttempt:
    """Single-use server-side state/nonce/PKCE verifier."""

    state: str
    nonce: str
    code_verifier: str
    redirect_uri: str


@dataclass(frozen=True)
class VerifiedOidcSession:
    """Verified OIDC user identity (tokens remain server-side only)."""

    issuer: str
    subject: str
    email: str | None
    name: str | None
    access_token: str
    roles: tuple[str, ...] = ()


def _extract_oidc_roles(claims: dict[str, Any], *, client_id: str) -> tuple[str, ...]:
    """Normalize OIDC role claims across Logto, Keycloak, and Keyrock formats."""
    found: list[str] = []
    raw_roles = claims.get("roles")
    if isinstance(raw_roles, list):
        for r in raw_roles:
            if isinstance(r, dict) and r.get("name"):
                found.append(str(r["name"]))
            elif isinstance(r, str) and r.strip():
                found.append(r.strip())
    elif isinstance(raw_roles, str) and raw_roles.strip():
        found.extend(p.strip() for p in raw_roles.split(",") if p.strip())

    realm_access = claims.get("realm_access")
    if isinstance(realm_access, dict) and isinstance(realm_access.get("roles"), list):
        found.extend(str(r).strip() for r in realm_access["roles"] if r and str(r).strip())

    resource_access = claims.get("resource_access")
    if isinstance(resource_access, dict):
        client_entry = resource_access.get(client_id)
        if isinstance(client_entry, dict) and isinstance(client_entry.get("roles"), list):
            found.extend(str(r).strip() for r in client_entry["roles"] if r and str(r).strip())

    return tuple(dict.fromkeys(found))


def pkce_challenge_s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


class LogtoOidcAdapter:
    """Confidential OIDC client for Logto third-party dashboard login."""

    def __init__(
        self,
        *,
        endpoint: str,
        client_id: str,
        client_secret: str,
        scopes: str = "openid profile email",
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._endpoint = endpoint.rstrip("/")
        self._client_id = client_id
        self._client_secret = client_secret
        self._scopes = scopes
        self._timeout = httpx.Timeout(timeout=timeout_seconds, connect=5.0)
        self._transport = transport
        self._cached_meta: OidcMetadata | None = None
        self._jwks_resolver: AsyncJwksKeyResolver | None = None

    async def discover(self) -> OidcMetadata:
        if self._cached_meta is not None:
            return self._cached_meta
        url = f"{self._endpoint}/oidc/.well-known/openid-configuration"
        async with httpx.AsyncClient(
            timeout=self._timeout, follow_redirects=False, transport=self._transport
        ) as client:
            resp = await client.get(url)
        if resp.status_code != 200:
            raise DomainError(
                code=ErrorCode.UPSTREAM_ERROR,
                message="Failed to discover Logto OIDC metadata.",
                http_status=503,
            )
        doc = resp.json()
        meta = OidcMetadata(
            issuer=str(doc["issuer"]),
            authorization_endpoint=str(doc["authorization_endpoint"]),
            token_endpoint=str(doc["token_endpoint"]),
            userinfo_endpoint=doc.get("userinfo_endpoint"),
            jwks_uri=str(doc["jwks_uri"]),
            end_session_endpoint=doc.get("end_session_endpoint"),
        )
        self._cached_meta = meta
        self._jwks_resolver = AsyncJwksKeyResolver(
            jwks_url=meta.jwks_uri,
            timeout_seconds=float(self._timeout.read or 10.0),
            transport=self._transport,
        )
        return meta

    async def create_login_redirect(self, *, redirect_uri: str) -> tuple[str, PendingAuthAttempt]:
        meta = await self.discover()
        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        code_verifier = secrets.token_urlsafe(48)
        attempt = PendingAuthAttempt(
            state=state,
            nonce=nonce,
            code_verifier=code_verifier,
            redirect_uri=redirect_uri,
        )
        query = urlencode(
            {
                "client_id": self._client_id,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": self._scopes,
                "state": state,
                "nonce": nonce,
                "code_challenge": pkce_challenge_s256(code_verifier),
                "code_challenge_method": "S256",
            }
        )
        return f"{meta.authorization_endpoint}?{query}", attempt

    async def exchange_code(
        self,
        *,
        code: str,
        attempt: PendingAuthAttempt,
        jwks_dict: dict[str, Any] | None = None,
    ) -> VerifiedOidcSession:
        meta = await self.discover()
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": attempt.redirect_uri,
            "client_id": self._client_id,
            "client_secret": self._client_secret,
            "code_verifier": attempt.code_verifier,
        }
        async with httpx.AsyncClient(
            timeout=self._timeout, follow_redirects=False, transport=self._transport
        ) as client:
            resp = await client.post(
                meta.token_endpoint,
                data=form,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
        if resp.status_code != 200:
            raise DomainError(
                code=ErrorCode.UNAUTHENTICATED,
                message="OIDC authorization code exchange failed.",
                http_status=401,
            )
        token_payload = resp.json()
        id_token = token_payload.get("id_token")
        access_token = str(token_payload.get("access_token") or "")
        if not id_token:
            raise DomainError(
                code=ErrorCode.UNAUTHENTICATED,
                message="OIDC token response did not include an id_token.",
                http_status=401,
            )

        claims = await self._verify_id_token(
            id_token=str(id_token),
            meta=meta,
            expected_nonce=attempt.nonce,
            jwks_dict=jwks_dict,
        )
        subject = str(claims["sub"])
        email = claims.get("email")
        email_verified = claims.get("email_verified") is True
        name = claims.get("name")

        # Optionally enrich profile from userinfo_endpoint; fall back to ID token claims on error.
        if meta.userinfo_endpoint and access_token:
            try:
                async with httpx.AsyncClient(
                    timeout=self._timeout, follow_redirects=False, transport=self._transport
                ) as client:
                    ui_resp = await client.get(
                        meta.userinfo_endpoint,
                        headers={"Authorization": f"Bearer {access_token}"},
                    )
                if ui_resp.status_code == 200:
                    ui = ui_resp.json()
                    if isinstance(ui, dict):
                        if ui.get("email"):
                            email = ui.get("email")
                            email_verified = ui.get("email_verified") is True
                        name = ui.get("name") or name
            except httpx.HTTPError:
                pass

        roles = _extract_oidc_roles(claims, client_id=self._client_id)
        return VerifiedOidcSession(
            issuer=meta.issuer,
            subject=subject,
            # Only a verified address is trusted: invitations are bound to the invited email.
            email=str(email) if email and email_verified else None,
            name=str(name) if name else None,
            access_token=access_token,
            roles=roles,
        )

    async def _verify_id_token(
        self,
        *,
        id_token: str,
        meta: OidcMetadata,
        expected_nonce: str,
        jwks_dict: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if self._jwks_resolver is None:
            self._jwks_resolver = AsyncJwksKeyResolver(
                jwks_url=meta.jwks_uri,
                timeout_seconds=float(self._timeout.read or 10.0),
                transport=self._transport,
            )
        try:
            key_obj = await self._jwks_resolver.resolve_signing_key(
                id_token, jwks_override=jwks_dict
            )
            if key_obj is None:
                raise DomainError(
                    code=ErrorCode.UNAUTHENTICATED,
                    message="Signing key not found in JWKS.",
                    http_status=401,
                )

            claims: dict[str, Any] = jwt.decode(
                id_token,
                key_obj,
                algorithms=["RS256", "ES256", "ES384", "ES512"],
                audience=self._client_id,
                issuer=meta.issuer,
                leeway=120,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except DomainError:
            raise
        except jwt.PyJWTError as exc:
            raise DomainError(
                code=ErrorCode.UNAUTHENTICATED,
                message=f"Invalid OIDC ID token: {exc}",
                http_status=401,
            ) from exc

        if claims.get("nonce") != expected_nonce:
            raise DomainError(
                code=ErrorCode.UNAUTHENTICATED,
                message="OIDC ID token nonce mismatch.",
                http_status=401,
            )
        return claims

    async def build_logout_url(self, *, post_logout_redirect_uri: str) -> str | None:
        meta = await self.discover()
        if not meta.end_session_endpoint:
            return None
        query = urlencode(
            {
                "client_id": self._client_id,
                "post_logout_redirect_uri": post_logout_redirect_uri,
            }
        )
        return f"{meta.end_session_endpoint}?{query}"
