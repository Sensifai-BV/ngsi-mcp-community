"""Pure domain errors and stable machine-readable error codes.

Error codes MUST remain canonical English identifiers and MUST NOT be localized.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    """Canonical stable error codes across MCP tools and HTTP APIs."""

    VALIDATION_FAILED = "VALIDATION_FAILED"
    UNAUTHENTICATED = "UNAUTHENTICATED"
    FORBIDDEN = "FORBIDDEN"
    INSUFFICIENT_SCOPE = "INSUFFICIENT_SCOPE"
    TENANT_ACCESS_DENIED = "TENANT_ACCESS_DENIED"
    ENTITLEMENT_DENIED = "ENTITLEMENT_DENIED"
    BROKER_NOT_FOUND = "BROKER_NOT_FOUND"
    BROKER_UNAVAILABLE = "BROKER_UNAVAILABLE"
    CAPABILITY_UNSUPPORTED = "CAPABILITY_UNSUPPORTED"
    ENTITY_NOT_FOUND = "ENTITY_NOT_FOUND"
    CONTEXT_NOT_ALLOWED = "CONTEXT_NOT_ALLOWED"
    SSRF_BLOCKED = "SSRF_BLOCKED"
    RESPONSE_TOO_LARGE = "RESPONSE_TOO_LARGE"
    UPSTREAM_ERROR = "UPSTREAM_ERROR"
    READ_ONLY_ENFORCED = "READ_ONLY_ENFORCED"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    NOT_FOUND = "NOT_FOUND"


@dataclass(eq=False)
class DomainError(Exception):
    """Typed domain exception translated at inbound boundaries without leaking secrets."""

    code: ErrorCode
    message: str
    retryable: bool = False
    http_status: int = 400
    details: dict[str, Any] | None = None

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"
