"""Pure domain models for FIWARE IoT Agent discovery, devices, and digital twin mappings."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from contextbridge.domain.broker import BrokerAuthMode, CapabilitySupport


class IoTAgentProtocol(StrEnum):
    """Supported FIWARE IoT Agent family variants."""

    JSON = "json"
    ULTRALIGHT = "ul"
    LWM2M = "lwm2m"
    LORAWAN = "lorawan"
    OPCUA = "opcua"


@dataclass(frozen=True)
class IoTAgentCapabilities:
    """Measured or declared northbound management API capabilities for an IoT Agent."""

    about_endpoint: CapabilitySupport = CapabilitySupport.NOT_TESTED
    services_api: CapabilitySupport = CapabilitySupport.NOT_TESTED
    devices_api: CapabilitySupport = CapabilitySupport.NOT_TESTED
    commands_support: CapabilitySupport = CapabilitySupport.NOT_TESTED
    ngsi_version: str = "v2"


@dataclass(frozen=True)
class IoTAgentProfile:
    """Installation-scoped FIWARE IoT Agent endpoint registered by an administrator."""

    agent_id: str
    installation_id: str
    display_name: str
    protocol: IoTAgentProtocol
    base_url: str
    broker_id: str | None = None
    allowed_tenants: tuple[str, ...] = ()
    auth_mode: BrokerAuthMode = BrokerAuthMode.NONE
    secret_ref: str | None = None
    enabled: bool = True
    version: str | None = None
    capabilities: IoTAgentCapabilities = field(default_factory=IoTAgentCapabilities)
    last_probed_at: datetime | None = None
    last_probe_ok: bool | None = None


@dataclass(frozen=True)
class RegisteredDevice:
    """Normalized device registration record from a FIWARE IoT Agent."""

    device_id: str
    entity_name: str
    entity_type: str
    protocol: str | None = None
    transport: str | None = None
    timezone: str | None = None
    attributes: tuple[dict[str, Any], ...] = ()
    lazy: tuple[dict[str, Any], ...] = ()
    commands: tuple[dict[str, Any], ...] = ()
    static_attributes: tuple[dict[str, Any], ...] = ()
    explicit_attrs: str | None = None
    ngsi_version: str | None = None


@dataclass(frozen=True)
class DeviceEntityMapping:
    """Explicit multi-device-to-asset Digital Twin relationship record."""

    installation_id: str
    agent_id: str
    device_id: str
    broker_id: str | None
    entity_id: str
    entity_type: str | None = None
    asset_id: str | None = None
    parent_entity_id: str | None = None
    location: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
