"""Stellio Context Broker outbound adapter."""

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


class StellioAdapter(BaseNgsiLdAdapter):
    """NGSI-LD adapter tailored to EGM Stellio (e.g., 2.39.1)."""

    vendor = BrokerVendor.STELLIO

    async def probe_capabilities(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
    ) -> tuple[BrokerCapabilities, str | None]:
        version: str | None = None
        source_id_ok = False
        headers = self._build_headers(profile, credentials, tenant=None)

        try:
            resp = await self._request(
                profile, "GET", "/ngsi-ld/v1/info/sourceIdentity", headers=headers
            )
            if resp.status_code == 200:
                source_id_ok = True
                data = resp.json()
                if isinstance(data, dict):
                    version = (
                        str(data.get("version") or data.get("contextSourceAlias") or "") or None
                    )
        except DomainError as exc:
            if (exc.details or {}).get("upstream_status") not in (404, 405):
                raise
            source_id_ok = False

        types_ok = await self._probe_get(profile, credentials, "/ngsi-ld/v1/types")
        attrs_ok = await self._probe_get(profile, credentials, "/ngsi-ld/v1/attributes")
        temporal_cap, subs_cap = await self._probe_temporal_and_subscriptions(profile, credentials)

        caps = BrokerCapabilities(
            spec_level="GS CIM 009 1.9.1 / TS 104 175",
            concise_option=CapabilitySupport.SUPPORTED
            if types_ok
            else CapabilitySupport.NOT_TESTED,
            key_values_option=CapabilitySupport.SUPPORTED
            if types_ok
            else CapabilitySupport.NOT_TESTED,
            pick_omit=CapabilitySupport.SUPPORTED if types_ok else CapabilitySupport.NOT_TESTED,
            geo_queries=CapabilitySupport.SUPPORTED if types_ok else CapabilitySupport.NOT_TESTED,
            scope_q=CapabilitySupport.SUPPORTED if types_ok else CapabilitySupport.NOT_TESTED,
            language_property=CapabilitySupport.SUPPORTED,
            json_property=CapabilitySupport.SUPPORTED,
            temporal_api=temporal_cap,
            subscriptions_api=subs_cap,
            list_attributes=CapabilitySupport.SUPPORTED
            if attrs_ok
            else CapabilitySupport.UNSUPPORTED,
            count_header=CapabilitySupport.SUPPORTED,
            source_identity=CapabilitySupport.SUPPORTED
            if source_id_ok
            else CapabilitySupport.VERSION_DEPENDENT,
            max_limit=100,
        )
        return caps, version
