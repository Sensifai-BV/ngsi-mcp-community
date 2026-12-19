"""Non-fabricated data provenance normalization across Context Brokers and IoT Agents."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ProvenanceRecord:
    """Verified, non-fabricated origin metadata for a Digital Twin entity."""

    broker_id: str
    vendor: str
    tenant: str | None
    retrieved_at: str
    observed_at: str | None = None
    modified_at: str | None = None
    created_at: str | None = None
    linked_device_ids: tuple[str, ...] = ()


def _first_timestamp(entity: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for key in keys:
        val = entity.get(key)
        if isinstance(val, dict):
            nested = val.get("observedAt") or val.get("value")
            if isinstance(nested, str) and nested.strip():
                return nested.strip()
        elif isinstance(val, list) and val:
            first = val[0]
            if isinstance(first, dict):
                nested = first.get("observedAt") or first.get("value")
                if isinstance(nested, str) and nested.strip():
                    return nested.strip()
        elif isinstance(val, str) and val.strip():
            return val.strip()

    # Check attribute-level observedAt on NGSI-LD Properties if no top-level timestamp exists
    if "observedAt" in keys:
        for attr_name, attr_val in entity.items():
            if attr_name in ("id", "type", "@context"):
                continue
            if isinstance(attr_val, dict):
                obs_raw = attr_val.get("observedAt")
                if isinstance(obs_raw, str) and obs_raw.strip():
                    return obs_raw.strip()
            elif isinstance(attr_val, list):
                for inst in attr_val:
                    if isinstance(inst, dict):
                        obs_raw = inst.get("observedAt")
                        if isinstance(obs_raw, str) and obs_raw.strip():
                            return obs_raw.strip()
    return None


def extract_entity_provenance(
    entity: dict[str, Any],
    *,
    broker_id: str,
    vendor: str,
    tenant: str | None,
    retrieved_at: str,
    linked_device_ids: tuple[str, ...] = (),
) -> ProvenanceRecord:
    """Build a ProvenanceRecord without ever fabricating missing broker timestamps."""
    return ProvenanceRecord(
        broker_id=broker_id,
        vendor=vendor,
        tenant=tenant,
        retrieved_at=retrieved_at,
        observed_at=_first_timestamp(
            entity, ("observedAt", "dateObserved", "TimeInstant", "timestamp")
        ),
        modified_at=_first_timestamp(entity, ("modifiedAt",)),
        created_at=_first_timestamp(entity, ("createdAt",)),
        linked_device_ids=linked_device_ids,
    )
