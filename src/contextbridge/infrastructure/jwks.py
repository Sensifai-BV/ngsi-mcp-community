"""Async HTTPX-based JWKS fetcher and cache avoiding urllib 403 WAF blocks."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx
import jwt


def match_jwk_key(jwks_dict: dict[str, Any], kid: str | None) -> Any | None:
    """Return a PyJWT signing key matching ``kid`` from a parsed JWKS dictionary."""
    keys = jwks_dict.get("keys")
    if not isinstance(keys, list) or not keys:
        return None
    if kid is not None:
        match = next((k for k in keys if isinstance(k, dict) and k.get("kid") == kid), None)
    elif len(keys) == 1 and isinstance(keys[0], dict):
        match = keys[0]
    else:
        match = None
    if match is None:
        return None
    return jwt.PyJWK.from_dict(match).key


class AsyncJwksKeyResolver:
    """Fetches and caches JWKS signing keys over HTTPX without blocking the event loop."""

    def __init__(
        self,
        *,
        jwks_url: str | None = None,
        static_jwks: dict[str, Any] | None = None,
        ttl_seconds: float = 300.0,
        refresh_cooldown_seconds: float = 5.0,
        timeout_seconds: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._jwks_url = jwks_url
        self._static_jwks = static_jwks
        self._ttl_seconds = ttl_seconds
        self._refresh_cooldown_seconds = refresh_cooldown_seconds
        self._timeout = httpx.Timeout(timeout=timeout_seconds, connect=5.0)
        self._transport = transport
        self._lock = asyncio.Lock()
        self._cached_jwks: dict[str, Any] | None = None
        self._cached_at: float = 0.0
        self._last_refresh_attempt: float = 0.0

    async def resolve_signing_key(
        self,
        token: str,
        *,
        jwks_override: dict[str, Any] | None = None,
    ) -> Any | None:
        """Resolve the verification key for ``token``'s header ``kid``."""
        header = jwt.get_unverified_header(token)
        raw_kid = header.get("kid")
        kid = str(raw_kid) if raw_kid is not None else None

        if jwks_override is not None:
            return match_jwk_key(jwks_override, kid)
        if self._static_jwks is not None:
            return match_jwk_key(self._static_jwks, kid)
        if not self._jwks_url:
            return None

        now = time.monotonic()
        if self._cached_jwks is not None and (now - self._cached_at) < self._ttl_seconds:
            cached_key = match_jwk_key(self._cached_jwks, kid)
            if cached_key is not None:
                return cached_key

        async with self._lock:
            now = time.monotonic()
            if self._cached_jwks is not None and (now - self._cached_at) < self._ttl_seconds:
                cached_key = match_jwk_key(self._cached_jwks, kid)
                if cached_key is not None:
                    return cached_key
            if (
                self._cached_jwks is not None
                and (now - self._last_refresh_attempt) < self._refresh_cooldown_seconds
            ):
                return match_jwk_key(self._cached_jwks, kid)

            self._last_refresh_attempt = now
            jwks_doc = await self._fetch_jwks()
            self._cached_jwks = jwks_doc
            self._cached_at = time.monotonic()
            return match_jwk_key(jwks_doc, kid)

    async def _fetch_jwks(self) -> dict[str, Any]:
        assert self._jwks_url is not None
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout,
                follow_redirects=False,
                transport=self._transport,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "sensifai-ngsi-mcp/1.0",
                },
            ) as client:
                resp = await client.get(self._jwks_url)
        except httpx.HTTPError as exc:
            raise jwt.PyJWKClientConnectionError(
                f"Failed to fetch JWKS from {self._jwks_url}: {exc}"
            ) from exc

        if resp.status_code != 200:
            raise jwt.PyJWKClientConnectionError(
                f"Failed to fetch JWKS from {self._jwks_url}: HTTP {resp.status_code}"
            )
        try:
            doc = resp.json()
        except ValueError as exc:
            raise jwt.PyJWKClientError("JWKS endpoint returned invalid JSON.") from exc
        if not isinstance(doc, dict) or not isinstance(doc.get("keys"), list):
            raise jwt.PyJWKClientError("JWKS response missing 'keys' list.")
        return doc
