"""Unit tests for offline Smart Data Models catalog, PyLD processing, and SSRF protection."""

from __future__ import annotations

import pytest

from contextbridge.adapters.outbound.smart_data_models import (
    ETSI_CORE_CONTEXT_V19,
    OfflineSmartDataModelsAdapter,
)
from contextbridge.domain import DomainError, ErrorCode


def test_offline_catalog_has_models_and_core_contexts() -> None:
    sdm = OfflineSmartDataModelsAdapter()
    models = sdm.list_bundled_models()
    names = {m["model"] for m in models}
    assert {"WeatherObserved", "AirQualityObserved", "WaterQualityObserved", "Device"} <= names
    assert sdm.get_bundled_model("WeatherObserved") is not None
    assert sdm.get_bundled_model("NonExistentModel") is None


@pytest.mark.parametrize(
    "blocked_url",
    [
        "file:///etc/passwd",
        "http://127.0.0.1:8080/context.jsonld",
        "http://169.254.169.254/latest/meta-data/",
        "https://localhost/context.jsonld",
        "https://10.0.0.5/context.jsonld",
        "https://evil.example.org/unbundled.jsonld",
    ],
)
def test_ssrf_and_unallowlisted_contexts_are_blocked(blocked_url: str) -> None:
    sdm = OfflineSmartDataModelsAdapter()
    with pytest.raises(DomainError) as exc_info:
        sdm.validate_context_urls((blocked_url,), broker_allowlist=())
    assert exc_info.value.code in {ErrorCode.SSRF_BLOCKED, ErrorCode.CONTEXT_NOT_ALLOWED}


def test_compact_entity_preserves_json_property_payload_verbatim() -> None:
    sdm = OfflineSmartDataModelsAdapter()
    raw = {
        "@context": ETSI_CORE_CONTEXT_V19,
        "id": "urn:ngsi-ld:Device:meter-01",
        "type": "Device",
        "calibration": {
            "type": "JsonProperty",
            "json": {
                "curve": [0.1, 1.0, 2.5],
                "nested": {"offset": -0.02, "preserveKeys": True},
            },
        },
        "name": {"type": "Property", "value": "Meter 01"},
    }
    compacted = sdm.compact_entity(raw, context_urls=(ETSI_CORE_CONTEXT_V19,))
    assert compacted["id"] == "urn:ngsi-ld:Device:meter-01"
    assert compacted["calibration"] == raw["calibration"]
