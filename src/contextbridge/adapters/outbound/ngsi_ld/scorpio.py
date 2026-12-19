"""Scorpio Context Broker outbound adapter."""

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


class ScorpioAdapter(BaseNgsiLdAdapter):
    """NGSI-LD adapter tailored to NEC Scorpio Broker (e.g., 6.0.x)."""

    vendor = BrokerVendor.SCORPIO
    _supports_temporal_count: bool = False

    async def probe_capabilities(
        self,
        profile: BrokerProfile,
        credentials: BrokerCredentials,
    ) -> tuple[BrokerCapabilities, str | None]:
        version: str | None = None
        headers = self._build_headers(profile, credentials, tenant=None, include_link_context=False)
        try:
            resp = await self._request(profile, "GET", "/q/info", headers=headers)
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, dict):
                    build = data.get("build", {})
                    if isinstance(build, dict) and build.get("version"):
                        version = str(build["version"])
        except DomainError as exc:
            if (exc.details or {}).get("upstream_status") not in (404, 405):
                raise

        types_ok = await self._probe_get(profile, credentials, "/ngsi-ld/v1/types")
        attrs_ok = await self._probe_get(profile, credentials, "/ngsi-ld/v1/attributes")
        temporal_cap, subs_cap = await self._probe_temporal_and_subscriptions(profile, credentials)

        caps = BrokerCapabilities(
            spec_level="GS CIM 009 1.6.1-1.9.x",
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
            source_identity=CapabilitySupport.VERSION_DEPENDENT,
            max_limit=100,
        )
        return caps, version
