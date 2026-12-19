"""Standalone reference example implementing a custom BrokerPort connector via the SDK."""

from __future__ import annotations

from typing import Any

from contextbridge.domain import (
    BrokerCapabilities,
    BrokerProfile,
    CapabilitySupport,
    EntityQuery,
    EntityResultPage,
    TemporalEntityQuery,
)
from contextbridge.ports import BrokerCredentials, BrokerPort
from contextbridge.sdk import ConnectorDescriptor, ConnectorKind


class StaticExampleBrokerConnector(BrokerPort):
    """Minimal read-only connector demonstrating how partners adapt custom telemetry APIs."""

    descriptor = ConnectorDescriptor(
        connector_id="sensifai-example-static-broker",
        display_name="Sensifai Example Static Connector",
        version="0.1.0",
        kind=ConnectorKind.CONTEXT_BROKER,
        protocol="NGSI-LD",
        supports_writes=False,
        supports_temporal=False,
    )

    def __init__(self, fixtures: list[dict[str, Any]]) -> None:
        self._fixtures = fixtures

    async def probe_capabilities(
        self, profile: BrokerProfile, credentials: BrokerCredentials
    ) -> tuple[BrokerCapabilities, str | None]:
        return (
            BrokerCapabilities(
                spec_level="NGSI-LD",
                concise_option=CapabilitySupport.SUPPORTED,
                key_values_option=CapabilitySupport.SUPPORTED,
                list_attributes=CapabilitySupport.SUPPORTED,
                temporal_api=CapabilitySupport.UNSUPPORTED,
                subscriptions_api=CapabilitySupport.UNSUPPORTED,
            ),
            self.descriptor.version,
        )

    async def list_types(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        keyword: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        seen = sorted({str(e.get("type") or "Unknown") for e in self._fixtures})
        if keyword:
            seen = [t for t in seen if keyword.lower() in t.lower()]
        return [{"typeName": t} for t in seen[:limit]]

    async def get_type_info(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        type_name: str,
        tenant: str | None,
    ) -> dict[str, Any]:
        count = sum(1 for e in self._fixtures if e.get("type") == type_name)
        return {"typeName": type_name, "entityCount": count}

    async def list_attributes(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        keyword: str | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        attrs = sorted(
            {k for e in self._fixtures for k in e.keys() if k not in ("id", "type", "@context")}
        )
        if keyword:
            attrs = [a for a in attrs if keyword.lower() in a.lower()]
        return [{"attributeName": a} for a in attrs[:limit]]

    async def get_entity(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        entity_id: str,
        tenant: str | None,
        pick: tuple[str, ...],
        omit: tuple[str, ...],
        projection: str,
    ) -> dict[str, Any]:
        for e in self._fixtures:
            if e.get("id") == entity_id:
                return dict(e)
        raise KeyError(entity_id)

    async def query_entities(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        query: EntityQuery,
        effective_tenant: str | None,
    ) -> EntityResultPage:
        items = [
            dict(e)
            for e in self._fixtures
            if not query.entity_type or e.get("type") == query.entity_type
        ]
        sliced = items[query.offset : query.offset + query.limit]
        return EntityResultPage(
            entities=tuple(sliced),
            returned_count=len(sliced),
            total_count=len(items),
            offset=query.offset,
            limit=query.limit,
            has_more=(query.offset + len(sliced)) < len(items),
        )

    async def query_temporal(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        query: TemporalEntityQuery,
        effective_tenant: str | None,
    ) -> EntityResultPage:
        return EntityResultPage(
            entities=(),
            returned_count=0,
            total_count=0,
            offset=query.offset,
            limit=query.limit,
            has_more=False,
        )

    async def list_subscriptions(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        tenant: str | None,
        limit: int,
        offset: int,
        max_response_bytes: int,
    ) -> EntityResultPage:
        return EntityResultPage(
            entities=(),
            returned_count=0,
            total_count=0,
            offset=offset,
            limit=limit,
            has_more=False,
        )

    async def get_subscription(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        subscription_id: str,
        tenant: str | None,
    ) -> dict[str, Any]:
        return {}

    async def upsert_entity(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        entity: dict[str, Any],
        tenant: str | None,
    ) -> dict[str, Any]:
        return {"status": "read_only_example"}

    async def patch_entity(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        entity_id: str,
        attributes: dict[str, Any],
        tenant: str | None,
    ) -> dict[str, Any]:
        return {"status": "read_only_example"}

    async def delete_entity(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        entity_id: str,
        tenant: str | None,
    ) -> dict[str, Any]:
        return {"status": "read_only_example"}

    async def create_subscription(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        subscription: dict[str, Any],
        tenant: str | None,
    ) -> dict[str, Any]:
        return {"status": "read_only_example"}

    async def delete_subscription(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
        *,
        subscription_id: str,
        tenant: str | None,
    ) -> dict[str, Any]:
        return {"status": "read_only_example"}
