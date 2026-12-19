"""Public typed Connector SDK for extending Sensifai NGSI MCP with custom adapters."""

from contextbridge.sdk.connector import (
    ConnectorDescriptor,
    ConnectorKind,
    verify_broker_connector_contract,
    verify_iot_agent_connector_contract,
)

__all__ = [
    "ConnectorDescriptor",
    "ConnectorKind",
    "verify_broker_connector_contract",
    "verify_iot_agent_connector_contract",
]
