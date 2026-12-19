"""Pure domain Digital Twin relationship extraction, hierarchy tiers, and query assistance."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from contextbridge.domain.broker import BrokerVendor
from contextbridge.domain.errors import DomainError, ErrorCode

_KNOWN_REF_ATTRS = frozenset(
    {
        "isPartOf",
        "locatedIn",
        "controlledAsset",
        "hasSensor",
        "hasDevice",
        "hasSubSystem",
        "parentEntityId",
        "subOrganization",
        "owner",
        "belongsTo",
    }
)

_HIERARCHY_RANK: dict[str, tuple[str, int]] = {
    "site": ("site", 1),
    "factory": ("site", 1),
    "plant": ("site", 1),
    "campus": ("site", 1),
    "building": ("building", 2),
    "facility": ("building", 2),
    "floor": ("floor", 3),
    "zone": ("floor", 3),
    "room": ("floor", 3),
    "line": ("line", 4),
    "productionline": ("line", 4),
    "cell": ("line", 4),
    "machine": ("machine", 5),
    "equipment": ("machine", 5),
    "pump": ("machine", 5),
    "robot": ("machine", 5),
    "asset": ("asset", 6),
    "device": ("device", 7),
    "iotdevice": ("device", 7),
    "sensor": ("sensor", 8),
    "temperaturesensor": ("sensor", 8),
    "sensorreading": ("sensor", 8),
    "weatherobserved": ("sensor", 8),
    "airqualityobserved": ("sensor", 8),
}


@dataclass(frozen=True)
class GraphEdge:
    """Normalized directed Digital Twin relationship edge."""

    source_id: str
    relationship_name: str
    target_id: str
    dataset_id: str | None = None
    source_tier: str = "ngsi_ld_relationship"
    observed_at: str | None = None
    cycle_detected: bool = False


def _looks_like_entity_ref(val: Any) -> str | None:
    if not isinstance(val, str):
        return None
    cleaned = val.strip()
    if not cleaned:
        return None
    if ":" in cleaned and not cleaned.startswith("{"):
        return cleaned
    return None


def extract_entity_relationships(entity: dict[str, Any]) -> tuple[GraphEdge, ...]:
    """Extract normalized edges from NGSI-LD Relationship/ListRelationship or NGSI-v2 refs."""
    source_id = str(entity.get("id") or "")
    if not source_id:
        return ()

    edges: list[GraphEdge] = []
    for attr_name, raw in entity.items():
        if attr_name in ("id", "type", "@context"):
            continue

        # Normalized NGSI-LD Relationship or multi-attribute list of Relationships
        instances = raw if isinstance(raw, list) else [raw]
        found_ld_rel = False
        for inst in instances:
            if not isinstance(inst, dict):
                continue
            attr_type = inst.get("type")
            if attr_type == "Relationship":
                found_ld_rel = True
                target = _looks_like_entity_ref(inst.get("object"))
                if target:
                    ds_id = inst.get("datasetId")
                    obs = inst.get("observedAt")
                    edges.append(
                        GraphEdge(
                            source_id=source_id,
                            relationship_name=attr_name,
                            target_id=target,
                            dataset_id=str(ds_id) if isinstance(ds_id, str) else None,
                            source_tier="ngsi_ld_relationship",
                            observed_at=str(obs) if isinstance(obs, str) else None,
                        )
                    )
            elif attr_type == "ListRelationship":
                found_ld_rel = True
                obj_list = inst.get("objectList")
                if isinstance(obj_list, list):
                    for item in obj_list:
                        target = (
                            _looks_like_entity_ref(item.get("object"))
                            if isinstance(item, dict)
                            else _looks_like_entity_ref(item)
                        )
                        if target:
                            edges.append(
                                GraphEdge(
                                    source_id=source_id,
                                    relationship_name=attr_name,
                                    target_id=target,
                                    source_tier="ngsi_ld_relationship",
                                )
                            )
            elif isinstance(inst.get("object"), str):
                # NGSI-v2 explicit Relationship attribute without exact LD type normalization
                found_ld_rel = True
                target = _looks_like_entity_ref(inst.get("object"))
                if target:
                    edges.append(
                        GraphEdge(
                            source_id=source_id,
                            relationship_name=attr_name,
                            target_id=target,
                            source_tier="ngsi_ld_relationship",
                        )
                    )

        if found_ld_rel:
            continue

        # KeyValues / NGSI-v2 ref* fallback
        is_ref_key = attr_name.startswith("ref") or attr_name in _KNOWN_REF_ATTRS
        if is_ref_key:
            scalar_or_list = raw if isinstance(raw, list) else [raw]
            for val in scalar_or_list:
                target = _looks_like_entity_ref(val)
                if target:
                    edges.append(
                        GraphEdge(
                            source_id=source_id,
                            relationship_name=attr_name,
                            target_id=target,
                            source_tier="ngsi_v2_ref",
                        )
                    )

    return tuple(edges)


def classify_hierarchy_tier(entity_type: str | None) -> tuple[str, int]:
    """Classify an entity type into standardized asset/device hierarchy tier & depth rank."""
    if not entity_type:
        return "other", 99
    normalized = entity_type.strip().rsplit("/", 1)[-1].rsplit("#", 1)[-1].lower()
    if normalized in _HIERARCHY_RANK:
        return _HIERARCHY_RANK[normalized]
    for key, pair in _HIERARCHY_RANK.items():
        if key in normalized:
            return pair
    return "asset", 6


class FilterOperator(StrEnum):
    """Safe deterministic semantic query filter operators."""

    EQ = "eq"
    NE = "ne"
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    MATCH = "match"


@dataclass(frozen=True)
class SemanticFilterClause:
    """Structured predicate translated into NGSI-LD or NGSI-v2 q syntax."""

    attribute: str
    operator: FilterOperator
    value: str | int | float | bool


@dataclass(frozen=True)
class SemanticQueryAssistance:
    """Deterministic translated filter query, schema alignment notes, and explanation."""

    vendor: BrokerVendor
    q_expression: str
    explanation: str
    known_attributes: tuple[str, ...] = ()
    unknown_attributes: tuple[str, ...] = ()
    warnings: tuple[str, ...] = field(default_factory=tuple)


_OP_MAP = {
    FilterOperator.EQ: "==",
    FilterOperator.NE: "!=",
    FilterOperator.GT: ">",
    FilterOperator.GTE: ">=",
    FilterOperator.LT: "<",
    FilterOperator.LTE: "<=",
    FilterOperator.MATCH: "~=",
}


def _format_ngsi_value(val: str | int | float | bool) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    escaped = str(val).replace('"', '\\"')
    return f'"{escaped}"'


def build_semantic_query_assistance(
    *,
    clauses: tuple[SemanticFilterClause, ...],
    vendor: BrokerVendor = BrokerVendor.ORION_LD,
    schema_properties: tuple[str, ...] = (),
) -> SemanticQueryAssistance:
    """Compile structured filter clauses deterministically without LLM execution."""
    if not clauses:
        raise DomainError(
            code=ErrorCode.VALIDATION_FAILED,
            message="At least one filter clause is required.",
            http_status=400,
        )

    parts: list[str] = []
    explanations: list[str] = []
    known: list[str] = []
    unknown: list[str] = []
    warnings: list[str] = []

    for clause in clauses:
        attr = clause.attribute.strip()
        if not attr or any(ch in attr for ch in (";", "\n", "\r", "'", '"')):
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message=f"Unsafe attribute identifier '{clause.attribute}'.",
                http_status=400,
            )
        op_sym = _OP_MAP[clause.operator]
        if clause.operator == FilterOperator.MATCH and vendor == BrokerVendor.ORION_V2:
            op_sym = "~="
        formatted_val = _format_ngsi_value(clause.value)
        parts.append(f"{attr}{op_sym}{formatted_val}")
        explanations.append(f"{attr} {clause.operator.value} {clause.value!r}")

        if schema_properties:
            if attr in schema_properties:
                known.append(attr)
            else:
                unknown.append(attr)

    if unknown and schema_properties:
        warnings.append(
            f"Attributes {unknown} are not declared in the bundled Smart Data Model schema."
        )

    return SemanticQueryAssistance(
        vendor=vendor,
        q_expression=";".join(parts),
        explanation=" AND ".join(explanations),
        known_attributes=tuple(dict.fromkeys(known)),
        unknown_attributes=tuple(dict.fromkeys(unknown)),
        warnings=tuple(warnings),
    )
