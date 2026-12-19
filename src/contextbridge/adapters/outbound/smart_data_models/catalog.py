"""Offline-safe JSON-LD 1.1 processor (PyLD 3.3.x) & bundled Smart Data Models catalog."""

from __future__ import annotations

import copy
import ipaddress
import socket
from typing import Any
from urllib.parse import urlparse

from pyld import jsonld

from contextbridge.adapters.outbound.safe_transport import is_disallowed_ip
from contextbridge.domain import DomainError, ErrorCode
from contextbridge.ports import SmartDataModelsPort

ETSI_CORE_CONTEXT_V19 = "https://uri.etsi.org/ngsi-ld/v1/ngsi-ld-core-context-v1.9.jsonld"
ETSI_CORE_CONTEXT_V18 = "https://uri.etsi.org/ngsi-ld/v1/ngsi-ld-core-context-v1.8.jsonld"
ETSI_CORE_CONTEXT_V17 = "https://uri.etsi.org/ngsi-ld/v1/ngsi-ld-core-context-v1.7.jsonld"
ETSI_CORE_CONTEXT_V16 = "https://uri.etsi.org/ngsi-ld/v1/ngsi-ld-core-context-v1.6.jsonld"

_BASE_ETSI_CONTEXT: dict[str, Any] = {
    "@context": {
        "ngsi-ld": "https://uri.etsi.org/ngsi-ld/",
        "id": "@id",
        "type": "@type",
        "Property": "https://uri.etsi.org/ngsi-ld/Property",
        "Relationship": "https://uri.etsi.org/ngsi-ld/Relationship",
        "GeoProperty": "https://uri.etsi.org/ngsi-ld/GeoProperty",
        "LanguageProperty": "https://uri.etsi.org/ngsi-ld/LanguageProperty",
        "VocabProperty": "https://uri.etsi.org/ngsi-ld/VocabProperty",
        "ListProperty": "https://uri.etsi.org/ngsi-ld/ListProperty",
        "ListRelationship": "https://uri.etsi.org/ngsi-ld/ListRelationship",
        "JsonProperty": "https://uri.etsi.org/ngsi-ld/JsonProperty",
        "value": "https://uri.etsi.org/ngsi-ld/hasValue",
        "valueList": "https://uri.etsi.org/ngsi-ld/hasValueList",
        "object": {"@id": "https://uri.etsi.org/ngsi-ld/hasObject", "@type": "@id"},
        "objectList": {"@id": "https://uri.etsi.org/ngsi-ld/hasObjectList", "@type": "@id"},
        "objectType": {"@id": "https://uri.etsi.org/ngsi-ld/hasObjectType", "@type": "@id"},
        "languageMap": {
            "@id": "https://uri.etsi.org/ngsi-ld/hasLanguageMap",
            "@container": "@language",
        },
        "vocab": {"@id": "https://uri.etsi.org/ngsi-ld/hasVocab", "@type": "@vocab"},
        "json": "https://uri.etsi.org/ngsi-ld/hasJSON",
        "unitCode": "https://uri.etsi.org/ngsi-ld/unitCode",
        "datasetId": {"@id": "https://uri.etsi.org/ngsi-ld/datasetId", "@type": "@id"},
        "observedAt": {
            "@id": "https://uri.etsi.org/ngsi-ld/observedAt",
            "@type": "http://www.w3.org/2001/XMLSchema#dateTime",
        },
        "createdAt": {
            "@id": "https://uri.etsi.org/ngsi-ld/createdAt",
            "@type": "http://www.w3.org/2001/XMLSchema#dateTime",
        },
        "modifiedAt": {
            "@id": "https://uri.etsi.org/ngsi-ld/modifiedAt",
            "@type": "http://www.w3.org/2001/XMLSchema#dateTime",
        },
        "location": "https://uri.etsi.org/ngsi-ld/location",
        "observationSpace": "https://uri.etsi.org/ngsi-ld/observationSpace",
        "operationSpace": "https://uri.etsi.org/ngsi-ld/operationSpace",
        "scope": "https://uri.etsi.org/ngsi-ld/scope",
    }
}

BUNDLED_CONTEXTS: dict[str, dict[str, Any]] = {
    ETSI_CORE_CONTEXT_V19: _BASE_ETSI_CONTEXT,
    ETSI_CORE_CONTEXT_V18: _BASE_ETSI_CONTEXT,
    ETSI_CORE_CONTEXT_V17: _BASE_ETSI_CONTEXT,
    ETSI_CORE_CONTEXT_V16: _BASE_ETSI_CONTEXT,
    "https://smartdatamodels.org/context.jsonld": {
        "@context": {
            **_BASE_ETSI_CONTEXT["@context"],
            "WeatherObserved": "https://smartdatamodels.org/dataModel.Weather/WeatherObserved",
            "AirQualityObserved": "https://smartdatamodels.org/dataModel.Environment/AirQualityObserved",
            "WaterQualityObserved": "https://smartdatamodels.org/dataModel.WaterQuality/WaterQualityObserved",
            "Device": "https://smartdatamodels.org/dataModel.Device/Device",
            "Building": "https://smartdatamodels.org/dataModel.Building/Building",
            "temperature": "https://smartdatamodels.org/dataModel.Weather/temperature",
            "relativeHumidity": "https://smartdatamodels.org/dataModel.Weather/relativeHumidity",
            "pm25": "https://smartdatamodels.org/dataModel.Environment/pm25",
            "pm10": "https://smartdatamodels.org/dataModel.Environment/pm10",
            "name": "https://schema.org/name",
            "dateObserved": "https://smartdatamodels.org/dateObserved",
        }
    },
}

BUNDLED_MODELS: list[dict[str, Any]] = [
    {
        "model": "WeatherObserved",
        "domain": "dataModel.Weather",
        "schemaRef": "https://smart-data-models.github.io/dataModel.Weather/WeatherObserved/schema.json",
        "contextUrl": "https://smartdatamodels.org/context.jsonld",
        "description": "An observation of weather conditions at a certain place and time.",
        "properties": [
            "location",
            "dateObserved",
            "temperature",
            "relativeHumidity",
            "windSpeed",
            "atmosphericPressure",
        ],
    },
    {
        "model": "AirQualityObserved",
        "domain": "dataModel.Environment",
        "schemaRef": "https://smart-data-models.github.io/dataModel.Environment/AirQualityObserved/schema.json",
        "contextUrl": "https://smartdatamodels.org/context.jsonld",
        "description": (
            "An observation of air quality parameters (PM2.5, PM10, NO2, O3) at a location."
        ),
        "properties": ["location", "dateObserved", "pm25", "pm10", "no2", "o3", "airQualityIndex"],
    },
    {
        "model": "WaterQualityObserved",
        "domain": "dataModel.WaterQuality",
        "schemaRef": "https://smart-data-models.github.io/dataModel.WaterQuality/WaterQualityObserved/schema.json",
        "contextUrl": "https://smartdatamodels.org/context.jsonld",
        "description": (
            "Water quality measurements (pH, turbidity, dissolved oxygen, conductivity)."
        ),
        "properties": [
            "location",
            "dateObserved",
            "pH",
            "turbidity",
            "dissolvedOxygen",
            "conductivity",
        ],
    },
    {
        "model": "Device",
        "domain": "dataModel.Device",
        "schemaRef": "https://smart-data-models.github.io/dataModel.Device/Device/schema.json",
        "contextUrl": "https://smartdatamodels.org/context.jsonld",
        "description": (
            "An apparatus (hardware + software + firmware) providing sensing or actuating "
            "capabilities."
        ),
        "properties": [
            "name",
            "category",
            "controlledProperty",
            "supportedProtocol",
            "deviceState",
            "controlledAsset",
        ],
    },
    {
        "model": "Building",
        "domain": "dataModel.Building",
        "schemaRef": "https://smart-data-models.github.io/dataModel.Building/Building/schema.json",
        "contextUrl": "https://smartdatamodels.org/context.jsonld",
        "description": "A building structure with address, location, category, and floors.",
        "required": ["id", "type", "category"],
        "properties": ["name", "location", "address", "category", "floorsAboveGround", "occupier"],
    },
    {
        "model": "Site",
        "domain": "dataModel.Manufacturing",
        "schemaRef": "https://smart-data-models.github.io/dataModel.Manufacturing/Site/schema.json",
        "contextUrl": "https://smartdatamodels.org/context.jsonld",
        "description": (
            "Industrial plant or facility site containing buildings and production lines."
        ),
        "required": ["id", "type", "name"],
        "properties": ["name", "location", "address", "hasSubSystem", "subOrganization"],
    },
    {
        "model": "ProductionLine",
        "domain": "dataModel.Manufacturing",
        "schemaRef": "https://smart-data-models.github.io/dataModel.Manufacturing/ProductionLine/schema.json",
        "contextUrl": "https://smartdatamodels.org/context.jsonld",
        "description": "Manufacturing production line or cell grouping machines and assets.",
        "required": ["id", "type"],
        "properties": ["name", "isPartOf", "locatedIn", "hasMachine", "status"],
    },
    {
        "model": "Machine",
        "domain": "dataModel.Manufacturing",
        "schemaRef": "https://smart-data-models.github.io/dataModel.Manufacturing/Machine/schema.json",
        "contextUrl": "https://smartdatamodels.org/context.jsonld",
        "description": (
            "Industrial machine or equipment producing operational telemetry via attached devices."
        ),
        "required": ["id", "type"],
        "properties": ["name", "isPartOf", "machineModel", "status", "hasDevice", "temperature"],
    },
]


def assert_safe_public_url(raw_url: str, *, allow_http_local: bool = False) -> str:
    """Validate URL scheme, credentials, and resolved IP addresses against SSRF."""
    try:
        parsed = urlparse(raw_url)
    except ValueError as exc:
        raise DomainError(
            code=ErrorCode.SSRF_BLOCKED,
            message="Malformed URL.",
            http_status=400,
        ) from exc

    if parsed.username or parsed.password:
        raise DomainError(
            code=ErrorCode.SSRF_BLOCKED,
            message="Embedded credentials in URLs are forbidden.",
            http_status=400,
        )

    allowed_schemes = ("https", "http") if allow_http_local else ("https",)
    if parsed.scheme not in allowed_schemes or not parsed.hostname:
        raise DomainError(
            code=ErrorCode.SSRF_BLOCKED,
            message=f"URL scheme '{parsed.scheme}' is not permitted.",
            http_status=400,
        )

    host = parsed.hostname
    if allow_http_local and host in ("localhost", "127.0.0.1", "::1"):
        return raw_url

    # Literal IP check
    try:
        literal_ip = ipaddress.ip_address(host)
    except ValueError:
        literal_ip = None

    if literal_ip is not None:
        if is_disallowed_ip(literal_ip):
            raise DomainError(
                code=ErrorCode.SSRF_BLOCKED,
                message=f"Target IP address '{literal_ip}' is blocked by SSRF policy.",
                http_status=403,
            )
        return raw_url

    if host.lower() in ("localhost", "localhost.localdomain") or host.lower().endswith(".internal"):
        raise DomainError(
            code=ErrorCode.SSRF_BLOCKED,
            message=f"Internal hostname '{host}' is blocked by SSRF policy.",
            http_status=403,
        )

    try:
        infos = socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)
    except OSError:
        # Offline environments cannot resolve external DNS; bundled contexts still work offline.
        return raw_url

    for _, _, _, _, sockaddr in infos:
        ip = ipaddress.ip_address(sockaddr[0])
        if is_disallowed_ip(ip):
            raise DomainError(
                code=ErrorCode.SSRF_BLOCKED,
                message=f"Resolved destination IP '{ip}' for '{host}' is blocked by SSRF policy.",
                http_status=403,
            )
    return raw_url


class OfflineSmartDataModelsAdapter(SmartDataModelsPort):
    """Offline-safe JSON-LD processor using PyLD 3.3.x with strict context allowlisting."""

    def __init__(self, extra_contexts: dict[str, dict[str, Any]] | None = None) -> None:
        self._contexts: dict[str, dict[str, Any]] = {
            **BUNDLED_CONTEXTS,
            **(extra_contexts or {}),
        }

    def _document_loader(self, url: str, _options: dict[str, Any] | None = None) -> dict[str, Any]:
        doc = self._contexts.get(url)
        if doc is None:
            raise DomainError(
                code=ErrorCode.CONTEXT_NOT_ALLOWED,
                message=f"JSON-LD @context '{url}' is not in the bundled/approved catalog.",
                http_status=403,
            )
        return {
            "contextUrl": None,
            "documentUrl": url,
            "document": copy.deepcopy(doc),
        }

    def validate_context_urls(
        self,
        context_urls: tuple[str, ...],
        *,
        broker_allowlist: tuple[str, ...],
    ) -> list[str]:
        approved = set(broker_allowlist) | set(self._contexts.keys())
        validated: list[str] = []
        for url in context_urls:
            assert_safe_public_url(url, allow_http_local=False)
            if url not in approved:
                raise DomainError(
                    code=ErrorCode.CONTEXT_NOT_ALLOWED,
                    message=f"Context URL '{url}' is not on the broker allowlist.",
                    http_status=403,
                )
            validated.append(url)
        return validated

    def compact_entity(
        self,
        entity: dict[str, Any],
        *,
        context_urls: tuple[str, ...],
    ) -> dict[str, Any]:
        """Expand and compact with bundled contexts while keeping JsonProperty payloads verbatim."""
        target_ctx = context_urls[0] if context_urls else ETSI_CORE_CONTEXT_V19
        if target_ctx not in self._contexts:
            target_ctx = ETSI_CORE_CONTEXT_V19

        # Extract JsonProperty attributes before JSON-LD processing per ETSI TS 104 175 §5.2.6.4.10
        preserved_json_props: dict[str, Any] = {}
        sanitized_entity: dict[str, Any] = {}
        for k, v in entity.items():
            if isinstance(v, dict) and v.get("type") == "JsonProperty":
                preserved_json_props[k] = copy.deepcopy(v)
            else:
                sanitized_entity[k] = v

        if "@context" not in sanitized_entity:
            sanitized_entity["@context"] = target_ctx

        try:
            expanded = jsonld.expand(sanitized_entity, {"documentLoader": self._document_loader})
            compacted = jsonld.compact(
                expanded,
                target_ctx,
                {"documentLoader": self._document_loader},
            )
        except DomainError:
            raise
        except Exception as exc:
            raise DomainError(
                code=ErrorCode.UPSTREAM_ERROR,
                message=f"JSON-LD compaction failed: {exc}",
                http_status=502,
            ) from exc

        if isinstance(compacted, dict):
            compacted.update(preserved_json_props)
            return compacted
        return entity

    def list_bundled_models(self, *, keyword: str | None = None) -> list[dict[str, Any]]:
        if not keyword or not keyword.strip():
            return copy.deepcopy(BUNDLED_MODELS)
        q = keyword.strip().lower()
        return [
            copy.deepcopy(m)
            for m in BUNDLED_MODELS
            if q in m["model"].lower() or q in m["domain"].lower() or q in m["description"].lower()
        ]

    def get_bundled_model(self, model_name: str) -> dict[str, Any] | None:
        target = model_name.strip().lower()
        for m in BUNDLED_MODELS:
            if m["model"].lower() == target:
                return copy.deepcopy(m)
        return None

    def validate_entity_against_model(
        self, entity: dict[str, Any], *, model_name: str | None = None
    ) -> dict[str, Any]:
        resolved_type = str(model_name or entity.get("type") or "").strip()
        if not resolved_type:
            return {
                "valid": False,
                "model": None,
                "missing_required": ["type"],
                "known_properties": [],
                "unknown_properties": [],
                "warnings": ["Entity has no 'type' field and no model_name was supplied."],
            }
        short_type = resolved_type.rsplit("/", 1)[-1].rsplit("#", 1)[-1]
        model = self.get_bundled_model(short_type)
        if model is None:
            return {
                "valid": False,
                "model": short_type,
                "schema_found": False,
                "missing_required": [],
                "known_properties": [],
                "unknown_properties": sorted(
                    k for k in entity.keys() if k not in ("id", "type", "@context")
                ),
                "warnings": [f"No bundled offline Smart Data Model found for '{short_type}'."],
            }

        required = list(model.get("required") or ("id", "type"))
        declared = set(model.get("properties") or ())
        missing_required = [
            req for req in required if req not in entity or entity[req] in (None, "")
        ]
        entity_attrs = sorted(k for k in entity.keys() if k not in ("id", "type", "@context"))
        known_props = [k for k in entity_attrs if k in declared]
        unknown_props = [k for k in entity_attrs if k not in declared]
        warnings: list[str] = []
        if missing_required:
            warnings.append(f"Missing required properties for {model['model']}: {missing_required}")
        if unknown_props:
            warnings.append(
                f"Additional properties beyond core {model['model']} summary: {unknown_props}"
            )
        return {
            "valid": len(missing_required) == 0,
            "model": model["model"],
            "domain": model["domain"],
            "schema_found": True,
            "schema_ref": model["schemaRef"],
            "context_url": model["contextUrl"],
            "missing_required": missing_required,
            "known_properties": known_props,
            "unknown_properties": unknown_props,
            "warnings": warnings,
        }
