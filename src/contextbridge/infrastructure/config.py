"""Typed, fail-fast configuration validation via pydantic-settings."""

from __future__ import annotations

import json
from typing import Literal

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _parse_list_setting(raw: str) -> list[str]:
    stripped = raw.strip()
    if not stripped:
        return []
    if stripped.startswith("["):
        try:
            loaded = json.loads(stripped)
            if isinstance(loaded, list):
                return [str(item).strip() for item in loaded if str(item).strip()]
        except json.JSONDecodeError:
            pass
    return [item.strip() for item in stripped.split(",") if item.strip()]


class Settings(BaseSettings):
    """Runtime settings with zero fake/default secrets."""

    model_config = SettingsConfigDict(
        env_file=None,
        case_sensitive=True,
        extra="ignore",
    )

    # Application
    APP_ENV: Literal["development", "test", "production"] = "production"
    PUBLIC_APP_URL: str = "http://127.0.0.1:8000"
    MCP_PUBLIC_URL: str = "http://127.0.0.1:8000/mcp"
    PORT: int = Field(default=8000, ge=1, le=65535)
    MCP_ALLOWED_HOSTS: str = Field(
        default="127.0.0.1:8000,localhost:8000",
        validation_alias=AliasChoices("MCP_ALLOWED_HOSTS", "ALLOWED_HOSTS"),
    )
    MCP_ALLOWED_ORIGINS: str = Field(
        default="http://127.0.0.1:8000,http://localhost:8000",
        validation_alias=AliasChoices("MCP_ALLOWED_ORIGINS", "ALLOWED_ORIGINS"),
    )
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    DEFAULT_INSTALLATION_ID: str = "default"
    ALLOW_LOCAL_HTTP_BROKERS: bool = False
    BROKER_WEBHOOK_SECRET: str | None = None
    WEB_DIST_DIR: str | None = None

    # Database (optional only in pure STDIO local dev; required when ASGI DB mode is enabled)
    DATABASE_URL: str | None = None
    DATABASE_POOL_SIZE: int = Field(
        default=5,
        ge=1,
        le=50,
        validation_alias=AliasChoices("DATABASE_POOL_SIZE", "DB_POOL_SIZE"),
    )
    DATABASE_CONNECT_TIMEOUT_SECONDS: int = Field(default=10, ge=1, le=60)

    # Dashboard OIDC (Logto)
    LOGTO_ENDPOINT: str | None = None
    LOGTO_CLIENT_ID: str | None = None
    LOGTO_CLIENT_SECRET: str | None = None
    LOGTO_SCOPES: str = "openid profile email"
    SESSION_SECRET: str | None = None

    # MCP OAuth 2.1 Resource Server
    MCP_AUTH_MODE: Literal["oauth2", "stdio_local"] = "oauth2"
    MCP_OAUTH_ISSUER: str | None = None
    MCP_RESOURCE_AUDIENCE: str | None = None
    MCP_JWKS_URL: str | None = None
    MCP_REQUIRED_SCOPES: str = "ngsi:read"

    # Observability & audit
    OTEL_EXPORTER_OTLP_ENDPOINT: str | None = None
    OTEL_SERVICE_NAME: str = "sensifai-ngsi-mcp"
    AUDIT_RETENTION_DAYS: int = Field(default=90, ge=1, le=3650)

    @model_validator(mode="after")
    def validate_boundaries(self) -> Settings:
        if self.APP_ENV == "production" and self.MCP_AUTH_MODE == "stdio_local":
            raise ValueError("MCP_AUTH_MODE=stdio_local is forbidden in production.")
        if self.MCP_AUTH_MODE == "oauth2":
            if not self.MCP_OAUTH_ISSUER or not self.MCP_RESOURCE_AUDIENCE:
                raise ValueError(
                    "MCP_OAUTH_ISSUER and MCP_RESOURCE_AUDIENCE are required "
                    "when MCP_AUTH_MODE=oauth2."
                )
        if self.LOGTO_ENDPOINT or self.LOGTO_CLIENT_ID:
            if not (self.LOGTO_ENDPOINT and self.LOGTO_CLIENT_ID and self.LOGTO_CLIENT_SECRET):
                raise ValueError(
                    "LOGTO_ENDPOINT, LOGTO_CLIENT_ID, and LOGTO_CLIENT_SECRET "
                    "must all be set together."
                )
        if self.SESSION_SECRET is not None and len(self.SESSION_SECRET) < 32:
            raise ValueError("SESSION_SECRET must be at least 32 characters.")
        return self

    def logto_issuer(self) -> str | None:
        """Logto's OIDC issuer is ``{LOGTO_ENDPOINT}/oidc``; normalise either spelling."""
        if not self.LOGTO_ENDPOINT:
            return None
        base = self.LOGTO_ENDPOINT.rstrip("/")
        return base if base.endswith("/oidc") else f"{base}/oidc"

    def allowed_hosts_list(self) -> list[str]:
        return _parse_list_setting(self.MCP_ALLOWED_HOSTS)

    def allowed_origins_list(self) -> list[str]:
        return _parse_list_setting(self.MCP_ALLOWED_ORIGINS)
