"""Typed Connector SDK contracts and deterministic verification helpers for external adapters."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from contextbridge.domain import (
    BrokerCapabilities,
    BrokerProfile,
    CapabilitySupport,
    EntityQuery,
    IoTAgentCapabilities,
    IoTAgentProfile,
)
from contextbridge.ports import BrokerCredentials, BrokerPort, IoTAgentPort


class ConnectorKind(StrEnum):
    """Supported extension adapter types for Sensifai NGSI MCP."""

    CONTEXT_BROKER = "context_broker"
    IOT_AGENT = "iot_agent"
    POLICY_ENGINE = "policy_engine"


@dataclass(frozen=True)
class ConnectorDescriptor:
    """Self-describing metadata declared by third-party or partner connectors."""

    connector_id: str
    display_name: str
    version: str
    kind: ConnectorKind
    protocol: str
    supports_writes: bool = False
    supports_temporal: bool = False


async def verify_broker_connector_contract(
    adapter: BrokerPort,
    profile: BrokerProfile,
    credentials: BrokerCredentials,
    *,
    sample_entity_id: str | None = None,
    tenant: str | None = None,
) -> dict[str, object]:
    """Run standardized contract assertions against any ``BrokerPort`` implementation."""
    caps, version = await adapter.probe_capabilities(profile, credentials)
    assert isinstance(caps, BrokerCapabilities)
    types = await adapter.list_types(profile, credentials, tenant=tenant, keyword=None, limit=10)
    page = await adapter.query_entities(
        profile,
        credentials,
        query=EntityQuery(broker_id=profile.broker_id, tenant=tenant, limit=5),
        effective_tenant=tenant,
    )
    fetched_sample = False
    if sample_entity_id:
        entity = await adapter.get_entity(
            profile,
            credentials,
            entity_id=sample_entity_id,
            tenant=tenant,
            pick=(),
            omit=(),
            projection="keyValues",
        )
        fetched_sample = str(entity.get("id") or "") == sample_entity_id

    return {
        "contract": "BrokerPort",
        "version": version,
        "types_count": len(types),
        "query_returned_count": page.returned_count,
        "fetched_sample_entity": fetched_sample,
        "capabilities_probed": caps.list_attributes != CapabilitySupport.NOT_TESTED,
    }


async def verify_iot_agent_connector_contract(
    adapter: IoTAgentPort,
    profile: IoTAgentProfile,
    credentials: BrokerCredentials,
    *,
    tenant: str | None = None,
) -> dict[str, object]:
    """Run standardized contract & secret-redaction checks on any ``IoTAgentPort``."""
    caps, version, about = await adapter.probe_agent(profile, credentials)
    assert isinstance(caps, IoTAgentCapabilities)
    services = await adapter.list_services(profile, credentials, tenant=tenant, limit=10)
    devices = await adapter.list_devices(profile, credentials, tenant=tenant, limit=10, offset=0)

    # Ensure apikey secrets are never returned plaintext by the connector
    for svc in services:
        if "apikey" in svc:
            assert svc["apikey"] == "[REDACTED]", "Connector leaked plaintext apikey in services!"

    return {
        "contract": "IoTAgentPort",
        "version": version,
        "about_keys": sorted(about.keys()),
        "services_count": len(services),
        "devices_count": len(devices),
    }
