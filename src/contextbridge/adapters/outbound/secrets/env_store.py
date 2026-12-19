"""Secret store adapter and validation helpers resolving broker credentials by secret_ref."""

from __future__ import annotations

import json
import os
import re

from contextbridge.domain import BrokerAuthMode, BrokerProfile, DomainError, ErrorCode
from contextbridge.ports import BrokerCredentials, SecretStorePort

_ENV_VAR_RE = re.compile(r"^[A-Z_][A-Z0-9_]{1,127}$")
ALLOWED_SECRET_REF_PREFIXES = ("bearer-env://", "env://")

# Environment variables holding this server's own credentials or platform secrets. A tenant-supplied
# secret_ref must never resolve them: the resolved value is sent to a tenant-chosen broker URL.
_RESERVED_ENV_PREFIXES = (
    "LOGTO_",
    "SENSIFAI_",
    "MCP_",
    "DATABASE_",
    "SESSION_",
    "OTEL_",
    "OPA_",
    "PG",
    "AWS_",
    "AZURE_",
    "GOOGLE_",
    "GCP_",
    "COOLIFY_",
    "KUBERNETES_",
    "GITHUB_",
    "CONTEXTBRIDGE_",
    "DOCKER_",
    "SSH_",
)
_RESERVED_ENV_NAMES = frozenset(
    {
        "BROKER_WEBHOOK_SECRET",
        "ABAC_RULES_JSON",
        "MARKETPLACE_PRICE_TIER_MAP_JSON",
        "PATH",
        "HOME",
        "USER",
        "HOSTNAME",
        "PUBLIC_APP_URL",
        "WEB_DIST_DIR",
    }
)
# Optional operator setting: when set (e.g. ``CB_BROKER_``), secret_ref names must start with it.
SECRET_REF_PREFIX_ENV = "SECRET_REF_REQUIRED_PREFIX"  # noqa: S105 (a variable name)


def _env_name_permitted(var_name: str) -> bool:
    if var_name in _RESERVED_ENV_NAMES or var_name.startswith(_RESERVED_ENV_PREFIXES):
        return False
    required = os.environ.get(SECRET_REF_PREFIX_ENV, "").strip()
    return not required or var_name.startswith(required)


def _check_secret_ref_syntax(cleaned: str) -> str:
    for prefix in ALLOWED_SECRET_REF_PREFIXES:
        if cleaned.startswith(prefix):
            var_name = cleaned.removeprefix(prefix)
            if not _ENV_VAR_RE.match(var_name):
                raise DomainError(
                    code=ErrorCode.VALIDATION_FAILED,
                    message=(
                        "secret_ref environment variable name must match [A-Z_][A-Z0-9_]{1,127}."
                    ),
                    http_status=400,
                )
            if not _env_name_permitted(var_name):
                raise DomainError(
                    code=ErrorCode.VALIDATION_FAILED,
                    message=(
                        f"secret_ref '{var_name}' names a reserved server variable or lacks the "
                        "operator-required prefix; use a dedicated broker credential variable."
                    ),
                    http_status=400,
                )
            return cleaned

    raise DomainError(
        code=ErrorCode.VALIDATION_FAILED,
        message=(
            "secret_ref must start with 'bearer-env://' or 'env://' "
            "(raw secrets must never be stored in configuration or PostgreSQL)."
        ),
        http_status=400,
    )


def validate_secret_ref(secret_ref: str | None, auth_mode: BrokerAuthMode) -> str | None:
    """Validate that credentials are passed strictly as approved environment references.

    Refuses raw tokens, passwords, or whitespace from UI/API inputs so secrets never reach DB.
    """
    cleaned = secret_ref.strip() if secret_ref is not None else None
    if auth_mode == BrokerAuthMode.NONE:
        if cleaned:
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message="secret_ref must be empty when auth_mode='none'.",
                http_status=400,
            )
        return None

    if not cleaned:
        raise DomainError(
            code=ErrorCode.VALIDATION_FAILED,
            message=f"secret_ref is required when auth_mode='{auth_mode.value}'.",
            http_status=400,
        )

    return _check_secret_ref_syntax(cleaned)


def validate_optional_secret_ref(secret_ref: str | None) -> str | None:
    """Validate an optional secret reference (e.g. webhook_secret_ref)."""
    cleaned = secret_ref.strip() if secret_ref is not None else None
    if not cleaned:
        return None
    return _check_secret_ref_syntax(cleaned)


def resolve_secret_string(secret_ref: str | None) -> str | None:
    """Resolve a plain secret string from ``env://VAR`` or ``bearer-env://VAR`` if present."""
    if not secret_ref:
        return None
    for prefix in ALLOWED_SECRET_REF_PREFIXES:
        if secret_ref.startswith(prefix):
            var_name = secret_ref.removeprefix(prefix)
            if not _env_name_permitted(var_name):
                return None
            val = os.environ.get(var_name, "").strip()
            return val or None
    return None


class EnvSecretStoreAdapter(SecretStorePort):
    """Resolves broker credentials from environment-injected secret references.

    Secret references look like ``env://MY_BROKER_HEADERS_JSON`` or ``bearer-env://MY_TOKEN``.
    """

    async def resolve_broker_credentials(
        self,
        profile: BrokerProfile,
        *,
        subject_token: str | None = None,
    ) -> BrokerCredentials:
        if profile.auth_mode == BrokerAuthMode.NONE:
            return BrokerCredentials(headers={})

        if not profile.secret_ref:
            raise DomainError(
                code=ErrorCode.BROKER_UNAVAILABLE,
                message=(
                    f"Broker '{profile.broker_id}' requires secret_ref for "
                    f"auth_mode={profile.auth_mode}."
                ),
                http_status=503,
            )

        ref_name = profile.secret_ref.split("://", 1)[-1]
        if not _env_name_permitted(ref_name):
            raise DomainError(
                code=ErrorCode.BROKER_UNAVAILABLE,
                message=f"Secret reference '{ref_name}' is not permitted for broker credentials.",
                http_status=503,
            )

        if profile.secret_ref.startswith("bearer-env://"):
            var_name = profile.secret_ref.removeprefix("bearer-env://")
            token = os.environ.get(var_name, "").strip()
            if not token:
                raise DomainError(
                    code=ErrorCode.BROKER_UNAVAILABLE,
                    message=f"Missing secret environment reference '{var_name}'.",
                    http_status=503,
                )
            return BrokerCredentials(headers={"Authorization": f"Bearer {token}"})

        if profile.secret_ref.startswith("env://"):
            var_name = profile.secret_ref.removeprefix("env://")
            raw = os.environ.get(var_name, "").strip()
            if not raw:
                raise DomainError(
                    code=ErrorCode.BROKER_UNAVAILABLE,
                    message=f"Missing secret environment reference '{var_name}'.",
                    http_status=503,
                )
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise DomainError(
                    code=ErrorCode.BROKER_UNAVAILABLE,
                    message=f"Invalid JSON secret in '{var_name}'.",
                    http_status=503,
                ) from exc
            if not isinstance(parsed, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in parsed.items()
            ):
                raise DomainError(
                    code=ErrorCode.BROKER_UNAVAILABLE,
                    message=f"Secret '{var_name}' must be a JSON string-to-string object.",
                    http_status=503,
                )
            return BrokerCredentials(headers=parsed)

        raise DomainError(
            code=ErrorCode.BROKER_UNAVAILABLE,
            message="Unsupported secret reference scheme.",
            http_status=503,
        )
