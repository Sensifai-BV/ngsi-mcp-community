"""Broker profiles, capability matrices, and tenant resolution invariants."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from contextbridge.domain.errors import DomainError, ErrorCode


class BrokerVendor(StrEnum):
    """Supported FIWARE Context Broker implementations."""

    ORION_LD = "orion-ld"
    STELLIO = "stellio"
    SCORPIO = "scorpio"
    ORION_V2 = "orion-v2"


class CapabilitySupport(StrEnum):
    """Explicit capability status — unknown features are never assumed supported."""

    SUPPORTED = "SUPPORTED"
    PARTIAL = "PARTIAL"
    UNSUPPORTED = "UNSUPPORTED"
    NOT_TESTED = "NOT_TESTED"
    VERSION_DEPENDENT = "VERSION_DEPENDENT"


class BrokerAuthMode(StrEnum):
    """Outbound credential strategy used by the MCP server to reach a broker."""

    NONE = "none"
    STATIC_HEADER = "static_header"
    CLIENT_CREDENTIALS = "client_credentials"
    TOKEN_EXCHANGE = "token_exchange"  # noqa: S105 - enum identifier, not a credential


@dataclass(frozen=True)
class BrokerCapabilities:
    """Per-broker feature support matrix populated from vendor defaults and live probes."""

    spec_level: str
    concise_option: CapabilitySupport = CapabilitySupport.NOT_TESTED
    key_values_option: CapabilitySupport = CapabilitySupport.NOT_TESTED
    pick_omit: CapabilitySupport = CapabilitySupport.NOT_TESTED
    geo_queries: CapabilitySupport = CapabilitySupport.NOT_TESTED
    scope_q: CapabilitySupport = CapabilitySupport.NOT_TESTED
    language_property: CapabilitySupport = CapabilitySupport.NOT_TESTED
    json_property: CapabilitySupport = CapabilitySupport.NOT_TESTED
    temporal_api: CapabilitySupport = CapabilitySupport.NOT_TESTED
    subscriptions_api: CapabilitySupport = CapabilitySupport.NOT_TESTED
    list_attributes: CapabilitySupport = CapabilitySupport.NOT_TESTED
    count_header: CapabilitySupport = CapabilitySupport.NOT_TESTED
    source_identity: CapabilitySupport = CapabilitySupport.NOT_TESTED
    max_limit: int = 100

    def is_supported(self, capability_name: str) -> bool:
        val = getattr(self, capability_name, CapabilitySupport.UNSUPPORTED)
        return val in (CapabilitySupport.SUPPORTED, CapabilitySupport.PARTIAL)


@dataclass(frozen=True)
class BrokerProfile:
    """Registered customer broker connection scoped to an installation."""

    broker_id: str
    installation_id: str
    display_name: str
    vendor: BrokerVendor
    base_url: str
    allowed_tenants: tuple[str, ...]
    allowed_context_urls: tuple[str, ...]
    auth_mode: BrokerAuthMode = BrokerAuthMode.NONE
    secret_ref: str | None = None
    allow_writes: bool = False
    allow_deletes: bool = False
    allow_subscription_writes: bool = False
    allow_temporal: bool = True
    temporal_base_url: str | None = None
    webhook_secret_ref: str | None = None
    enabled: bool = True
    version: str | None = None
    capabilities: BrokerCapabilities = BrokerCapabilities(spec_level="NGSI-LD")
    last_probed_at: datetime | None = None
    last_probe_ok: bool | None = None


def resolve_effective_tenant(
    *,
    requested_tenant: str | None,
    principal_tenants: tuple[str, ...],
    broker_allowed_tenants: tuple[str, ...],
) -> str | None:
    """Resolve the single NGSI-LD tenant header allowed for this request.

    - If neither principal nor broker restricts tenants (single-tenant default), returns
      ``requested_tenant`` only when explicitly permitted or ``None`` for default tenant.
    - If ``principal_tenants`` or ``broker_allowed_tenants`` is non-empty, ``requested_tenant``
      must lie in their intersection; otherwise raises ``TENANT_ACCESS_DENIED``.
    """
    if requested_tenant is not None:
        clean = requested_tenant.strip()
        if not clean:
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message="Tenant identifier cannot be blank.",
                http_status=400,
            )
        if principal_tenants and clean not in principal_tenants:
            raise DomainError(
                code=ErrorCode.TENANT_ACCESS_DENIED,
                message="Caller is not authorized for the requested tenant.",
                http_status=403,
            )
        if broker_allowed_tenants and clean not in broker_allowed_tenants:
            raise DomainError(
                code=ErrorCode.TENANT_ACCESS_DENIED,
                message="Broker profile does not allow the requested tenant.",
                http_status=403,
            )
        return clean

    # No explicit tenant requested: intersect allowed sets if constrained.
    if principal_tenants and broker_allowed_tenants:
        intersection = [t for t in principal_tenants if t in broker_allowed_tenants]
        if not intersection:
            raise DomainError(
                code=ErrorCode.TENANT_ACCESS_DENIED,
                message="No overlapping tenant authorization between caller and broker.",
                http_status=403,
            )
        return intersection[0]
    if principal_tenants:
        return principal_tenants[0]
    if broker_allowed_tenants:
        return broker_allowed_tenants[0]
    return None
