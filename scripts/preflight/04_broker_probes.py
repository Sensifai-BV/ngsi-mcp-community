"""Preflight 04: Run capability probes against live Orion-LD 1.13.0, Scorpio 6.0.2,
and Stellio 2.39.1 containers and emit JSON evidence for the broker compatibility matrix.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx

BROKERS = {
    "orion-ld": "http://127.0.0.1:11026",
    "scorpio": "http://127.0.0.1:19090",
    "stellio": "http://127.0.0.1:18083",
}

ENTITY_ID = "urn:ngsi-ld:WeatherObserved:Preflight-Berlin-01"
ENTITY_PAYLOAD = {
    "id": ENTITY_ID,
    "type": "WeatherObserved",
    "scope": ["/EU/DE/Berlin"],
    "location": {
        "type": "GeoProperty",
        "value": {"type": "Point", "coordinates": [13.405, 52.52]},
    },
    "temperature": {
        "type": "Property",
        "value": 12.5,
        "unitCode": "CEL",
        "observedAt": "2026-11-30T09:00:00Z",
    },
    "name": {
        "type": "LanguageProperty",
        "languageMap": {"en": "Berlin Station", "de": "Messstation Berlin", "fr": "Station Berlin"},
    },
}


async def wait_ready(client: httpx.AsyncClient, name: str, base: str) -> dict[str, Any]:
    health_paths = {
        "orion-ld": ["/version"],
        "scorpio": ["/q/health", "/ngsi-ld/v1/types"],
        "stellio": ["/actuator/health", "/ngsi-ld/v1/info/sourceIdentity", "/ngsi-ld/v1/types"],
    }[name]
    for _ in range(90):
        for path in health_paths:
            try:
                r = await client.get(f"{base}{path}")
                if r.status_code < 500:
                    return {"ready_path": path, "status": r.status_code, "body": r.text[:400]}
            except httpx.HTTPError:
                pass
        await asyncio.sleep(2.0)
    raise RuntimeError(f"Broker {name} at {base} did not become ready")


async def probe_broker(name: str, base: str) -> dict[str, Any]:
    out: dict[str, Any] = {"base_url": base}
    async with httpx.AsyncClient(timeout=10.0) as client:
        out["readiness"] = await wait_ready(client, name, base)

        # Clean up any leftover entity first
        await client.delete(f"{base}/ngsi-ld/v1/entities/{ENTITY_ID}")

        # 1. Create entity (plain application/json with default core context)
        r_create = await client.post(
            f"{base}/ngsi-ld/v1/entities",
            headers={"Content-Type": "application/json"},
            json=ENTITY_PAYLOAD,
        )
        out["create_entity_with_scope"] = {
            "status": r_create.status_code,
            "body": r_create.text[:300],
        }
        if r_create.status_code >= 400:
            payload_no_scope = {k: v for k, v in ENTITY_PAYLOAD.items() if k != "scope"}
            r_create2 = await client.post(
                f"{base}/ngsi-ld/v1/entities",
                headers={"Content-Type": "application/json"},
                json=payload_no_scope,
            )
            out["create_entity_fallback_no_scope"] = {
                "status": r_create2.status_code,
                "body": r_create2.text[:300],
            }
            if r_create2.status_code >= 400:
                payload_minimal = {k: v for k, v in payload_no_scope.items() if k != "name"}
                r_create3 = await client.post(
                    f"{base}/ngsi-ld/v1/entities",
                    headers={"Content-Type": "application/json"},
                    json=payload_minimal,
                )
                out["create_entity_fallback_minimal"] = {
                    "status": r_create3.status_code,
                    "body": r_create3.text[:300],
                }

        # 2. List types
        r_types = await client.get(f"{base}/ngsi-ld/v1/types")
        out["list_types"] = {
            "status": r_types.status_code,
            "body": r_types.json() if r_types.status_code == 200 else r_types.text[:300],
        }

        # 3. List attributes
        r_attrs = await client.get(f"{base}/ngsi-ld/v1/attributes")
        out["list_attributes"] = {
            "status": r_attrs.status_code,
            "body": r_attrs.json() if r_attrs.status_code == 200 else r_attrs.text[:300],
        }

        # 4. Query entities + count=true + options=keyValues vs concise + pick
        for label, params in [
            ("query_normalized_count", {"type": "WeatherObserved", "count": "true", "limit": "10"}),
            ("query_keyValues", {"type": "WeatherObserved", "options": "keyValues", "limit": "10"}),
            ("query_concise", {"type": "WeatherObserved", "options": "concise", "limit": "10"}),
            (
                "query_pick",
                {"type": "WeatherObserved", "pick": "id,type,temperature", "limit": "10"},
            ),
            (
                "query_geo_near",
                {
                    "type": "WeatherObserved",
                    "georel": "near;maxDistance==5000",
                    "geometry": "Point",
                    "coordinates": "[13.40,52.52]",
                },
            ),
            ("query_scopeQ", {"type": "WeatherObserved", "scopeQ": "/EU/DE/#"}),
        ]:
            r = await client.get(f"{base}/ngsi-ld/v1/entities", params=params)
            out[label] = {
                "status": r.status_code,
                "ngsild_results_count": r.headers.get("NGSILD-Results-Count"),
                "count_returned": len(r.json())
                if r.status_code == 200 and isinstance(r.json(), list)
                else None,
                "error_preview": r.text[:250] if r.status_code >= 400 else None,
            }

        # 5. Cleanup
        await client.delete(f"{base}/ngsi-ld/v1/entities/{ENTITY_ID}")
    return out


async def main() -> None:
    results = {}
    for name, base in BROKERS.items():
        print(f"Probing {name} at {base}...")
        results[name] = await probe_broker(name, base)
    out_path = Path("docs/verification/artifacts/broker-probes.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")  # noqa: ASYNC240
    print(f"Saved broker probe results to {out_path}")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
