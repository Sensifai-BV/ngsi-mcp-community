"""Orion-LD Context Broker outbound adapter."""

from __future__ import annotations

from contextbridge.adapters.outbound.ngsi_ld.base import BaseNgsiLdAdapter
from contextbridge.domain import (
    BrokerCapabilities,
    BrokerProfile,
    BrokerVendor,
    CapabilitySupport,
    DomainError,
)
from contextbridge.ports import BrokerCredentials


class OrionLdAdapter(BaseNgsiLdAdapter):
    """NGSI-LD adapter tailored to FIWARE Orion-LD (e.g., 1.13.0)."""

    vendor = BrokerVendor.ORION_LD

    async def probe_capabilities(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
    ) -> tuple[BrokerCapabilities, str | None]:
        version: str | None = None
        headers = self._build_headers(profile, credentials, tenant=None, include_link_context=False)
        try:
            resp = await self._request(profile, "GET", "/version", headers=headers)
            data = resp.json()
            if isinstance(data, dict):
                version = str(data.get("orionld version") or data.get("version") or "") or None
        except DomainError as exc:
            if (exc.details or {}).get("upstream_status") not in (404, 405):
                raise

        # Verify types, attributes, concise, pick, and scopeQ non-destructively against live broker
        types_ok = await self._probe_get(profile, credentials, "/ngsi-ld/v1/types")
        attrs_ok = await self._probe_get(profile, credentials, "/ngsi-ld/v1/attributes")
        concise_ok = await self._probe_get(
            profile, credentials, "/ngsi-ld/v1/entities?limit=1&options=concise"
        )
        pick_ok = await self._probe_get(
            profile, credentials, "/ngsi-ld/v1/entities?limit=1&pick=id,type"
        )
        scope_q_ok = await self._probe_get(
            profile, credentials, "/ngsi-ld/v1/entities?limit=1&scopeQ=/test"
        )
        temporal_cap, subs_cap = await self._probe_temporal_and_subscriptions(profile, credentials)

        caps = BrokerCapabilities(
            spec_level="GS CIM 009 ~1.6.1+ (core context v1.9)",
            concise_option=(
                CapabilitySupport.SUPPORTED if concise_ok else CapabilitySupport.UNSUPPORTED
            ),
            key_values_option=(
                CapabilitySupport.SUPPORTED if types_ok else CapabilitySupport.NOT_TESTED
            ),
            pick_omit=CapabilitySupport.SUPPORTED if pick_ok else CapabilitySupport.UNSUPPORTED,
            geo_queries=CapabilitySupport.SUPPORTED if types_ok else CapabilitySupport.NOT_TESTED,
            scope_q=CapabilitySupport.SUPPORTED if scope_q_ok else CapabilitySupport.UNSUPPORTED,
            language_property=CapabilitySupport.UNSUPPORTED,
            json_property=CapabilitySupport.VERSION_DEPENDENT,
            temporal_api=temporal_cap,
            subscriptions_api=subs_cap,
            list_attributes=CapabilitySupport.SUPPORTED
            if attrs_ok
            else CapabilitySupport.UNSUPPORTED,
            count_header=CapabilitySupport.SUPPORTED,
            source_identity=CapabilitySupport.UNSUPPORTED,
            max_limit=100,
        )
        return caps, version
