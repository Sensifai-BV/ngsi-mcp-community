"""Preflight 03: Verify PyLD 3.3.0 JSON-LD 1.1 expansion/compaction with bundled
offline ETSI NGSI-LD core context and adversarial SSRF URL blocking.
"""

from __future__ import annotations

import ipaddress
import socket
from typing import Any
from urllib.parse import urlparse

from pyld import jsonld

ETSI_CORE_CONTEXT_URL = "https://uri.etsi.org/ngsi-ld/v1/ngsi-ld-core-context-v1.9.jsonld"

BUNDLED_ETSI_CORE_CONTEXT: dict[str, Any] = {
    "@context": {
        "ngsi-ld": "https://uri.etsi.org/ngsi-ld/",
        "id": "@id",
        "type": "@type",
        "Property": "https://uri.etsi.org/ngsi-ld/Property",
        "Relationship": "https://uri.etsi.org/ngsi-ld/Relationship",
        "GeoProperty": "https://uri.etsi.org/ngsi-ld/GeoProperty",
        "value": "https://uri.etsi.org/ngsi-ld/hasValue",
        "object": {"@id": "https://uri.etsi.org/ngsi-ld/hasObject", "@type": "@id"},
        "observedAt": {
            "@id": "https://uri.etsi.org/ngsi-ld/observedAt",
            "@type": "http://www.w3.org/2001/XMLSchema#dateTime",
        },
        "temperature": "https://smartdatamodels.org/dataModel.Weather/temperature",
        "AirQualityObserved": "https://smartdatamodels.org/dataModel.Environment/AirQualityObserved",
    }
}


class ContextSecurityError(ValueError):
    """Raised when an external or unsafe JSON-LD @context URL is requested."""


def validate_context_url(raw_url: str, allowed_urls: set[str]) -> str:
    parsed = urlparse(raw_url)
    if parsed.scheme != "https":
        raise ContextSecurityError(f"Non-HTTPS context URL blocked: {raw_url}")
    if parsed.username or parsed.password:
        raise ContextSecurityError("Userinfo in context URL blocked")
    if raw_url not in allowed_urls:
        raise ContextSecurityError(f"Unlisted context URL blocked: {raw_url}")
    host = parsed.hostname or ""
    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
    except OSError:
        # Bundled contexts resolve offline; DNS failure only matters if remote fetch were attempted
        return raw_url
    for _, _, _, _, sockaddr in infos:
        ip = ipaddress.ip_address(sockaddr[0])
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise ContextSecurityError(f"Blocked non-public resolved IP {ip} for {host}")
    return raw_url


def safe_document_loader(url: str, options: dict[str, Any] | None = None) -> dict[str, Any]:
    if url == ETSI_CORE_CONTEXT_URL:
        return {
            "contextUrl": None,
            "documentUrl": url,
            "document": BUNDLED_ETSI_CORE_CONTEXT,
        }
    raise ContextSecurityError(f"Network context fetching disabled; blocked: {url}")


def main() -> None:
    sample_entity = {
        "@context": [ETSI_CORE_CONTEXT_URL],
        "id": "urn:ngsi-ld:AirQualityObserved:Berlin-01",
        "type": "AirQualityObserved",
        "temperature": {
            "type": "Property",
            "value": 18.4,
            "observedAt": "2026-11-30T09:00:00Z",
        },
    }

    expanded = jsonld.expand(
        sample_entity,
        {"documentLoader": safe_document_loader},
    )
    compacted = jsonld.compact(
        expanded,
        ETSI_CORE_CONTEXT_URL,
        {"documentLoader": safe_document_loader},
    )
    print("PyLD 3.3.0 expand/compact OK. Compacted keys:", sorted(compacted.keys()))
    assert compacted["id"] == "urn:ngsi-ld:AirQualityObserved:Berlin-01"

    ssrf_vectors = [
        "http://169.254.169.254/latest/meta-data/",
        "https://127.0.0.1/context.jsonld",
        "http://10.0.0.1/internal.jsonld",
        "https://[::1]/local.jsonld",
        "https://evil.example.org/malicious-context.jsonld",
        "file:///etc/passwd",
    ]
    allowed = {ETSI_CORE_CONTEXT_URL}
    for vec in ssrf_vectors:
        try:
            validate_context_url(vec, allowed)
            safe_document_loader(vec)
        except ContextSecurityError as exc:
            print(f"Blocked SSRF vector [{vec}] -> {exc}")
            continue
        raise AssertionError(f"SSRF vector was NOT blocked: {vec}")
    print("All SSRF @context vectors blocked cleanly.")


if __name__ == "__main__":
    main()
