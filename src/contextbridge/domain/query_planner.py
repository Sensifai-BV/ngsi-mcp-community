"""Deterministic query planner across NGSI-LD, NGSI-v2, Temporal, and IoT Agents."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from contextbridge.domain.broker import BrokerProfile, BrokerVendor, CapabilitySupport
from contextbridge.domain.entity import EntityQuery, ProjectionFormat, TemporalEntityQuery
from contextbridge.domain.iot_agent import IoTAgentProfile


class QueryTargetKind(StrEnum):
    """Unified semantic backend target categories."""

    NGSI_LD = "ngsi_ld"
    NGSI_V2 = "ngsi_v2"
    TEMPORAL_NATIVE = "temporal_native"
    TEMPORAL_QUANTUMLEAP = "temporal_quantumleap"
    IOT_AGENT = "iot_agent"


@dataclass(frozen=True)
class QueryPlanStep:
    """Single executable step produced by the unified query planner."""

    target_id: str
    target_kind: QueryTargetKind
    tenant: str | None
    effective_projection: str | None = None
    capabilities_used: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class QueryPlan:
    """Explainable query plan detailing selected steps, capability checks, and skipped targets."""

    operation: str
    steps: tuple[QueryPlanStep, ...] = ()
    skipped_targets: dict[str, str] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    fallback_applied: bool = False


def plan_entity_query(
    *,
    brokers: tuple[BrokerProfile, ...],
    query_entity_type: str | None = None,
    entity_ids: tuple[str, ...] = (),
    projection: ProjectionFormat = ProjectionFormat.KEY_VALUES,
    has_q_filter: bool = False,
    has_geo_filter: bool = False,
    has_scope_filter: bool = False,
    has_pick_or_omit: bool = False,
    requested_tenant: str | None = None,
    iot_agents: tuple[IoTAgentProfile, ...] = (),
) -> QueryPlan:
    """Build a deterministic execution plan across eligible brokers (and linked IoT Agents)."""
    steps: list[QueryPlanStep] = []
    skipped: dict[str, str] = {}
    warnings: list[str] = []
    fallback_applied = False

    for broker in brokers:
        if not broker.enabled:
            skipped[broker.broker_id] = "broker_disabled"
            continue

        caps = broker.capabilities
        notes: list[str] = []
        used_caps: list[str] = []
        eff_proj = projection

        if broker.vendor == BrokerVendor.ORION_V2:
            if projection == ProjectionFormat.CONCISE:
                eff_proj = ProjectionFormat.KEY_VALUES
                fallback_applied = True
                notes.append("ngsi_v2_no_concise:fallback_to_keyValues")
            if has_scope_filter and caps.scope_q == CapabilitySupport.UNSUPPORTED:
                skipped[broker.broker_id] = "scope_q_unsupported_on_orion_v2"
                continue
        else:
            if (
                projection == ProjectionFormat.CONCISE
                and caps.concise_option == CapabilitySupport.UNSUPPORTED
            ):
                eff_proj = ProjectionFormat.KEY_VALUES
                fallback_applied = True
                notes.append("concise_unsupported:fallback_to_keyValues")

        if has_geo_filter:
            if caps.geo_queries == CapabilitySupport.UNSUPPORTED:
                skipped[broker.broker_id] = "geo_queries_unsupported"
                continue
            used_caps.append("geo_queries")
        if has_scope_filter:
            if caps.scope_q == CapabilitySupport.UNSUPPORTED:
                skipped[broker.broker_id] = "scope_q_unsupported"
                continue
            used_caps.append("scope_q")
        if has_pick_or_omit:
            if caps.pick_omit == CapabilitySupport.UNSUPPORTED:
                notes.append("pick_omit_unsupported:client_side_projection_needed")
                fallback_applied = True
            else:
                used_caps.append("pick_omit")
        if has_q_filter:
            used_caps.append("q_filter")

        if broker.vendor == BrokerVendor.ORION_V2:
            target_kind = QueryTargetKind.NGSI_V2
        else:
            target_kind = QueryTargetKind.NGSI_LD

        steps.append(
            QueryPlanStep(
                target_id=broker.broker_id,
                target_kind=target_kind,
                tenant=requested_tenant,
                effective_projection=eff_proj.value,
                capabilities_used=tuple(used_caps),
                notes=tuple(notes),
            )
        )

    if query_entity_type or entity_ids:
        linked_ids = {s.target_id for s in steps}
        for agent in iot_agents:
            if agent.enabled and agent.broker_id in linked_ids:
                steps.append(
                    QueryPlanStep(
                        target_id=agent.agent_id,
                        target_kind=QueryTargetKind.IOT_AGENT,
                        tenant=requested_tenant,
                        capabilities_used=("devices_api",),
                        notes=("device_provenance_enrichment_available",),
                    )
                )

    if not steps and brokers:
        warnings.append("No eligible brokers matched the query capability requirements.")

    return QueryPlan(
        operation="entity_query",
        steps=tuple(steps),
        skipped_targets=skipped,
        warnings=tuple(warnings),
        fallback_applied=fallback_applied,
    )


def plan_from_entity_query(
    query: EntityQuery,
    *,
    brokers: tuple[BrokerProfile, ...],
    iot_agents: tuple[IoTAgentProfile, ...] = (),
) -> QueryPlan:
    """Convenience planner entrypoint from an ``EntityQuery`` object."""
    return plan_entity_query(
        brokers=brokers,
        query_entity_type=query.entity_type,
        entity_ids=(query.id_pattern,) if query.id_pattern else (),
        projection=query.projection,
        has_q_filter=bool(query.q),
        has_geo_filter=bool(query.georel),
        has_scope_filter=bool(query.scope_q),
        has_pick_or_omit=bool(query.pick or query.omit),
        requested_tenant=query.tenant,
        iot_agents=iot_agents,
    )


def plan_temporal_query(
    query: TemporalEntityQuery,
    *,
    brokers: tuple[BrokerProfile, ...],
) -> QueryPlan:
    """Build a capability-checked temporal query plan across NGSI-LD Temporal & QuantumLeap."""
    steps: list[QueryPlanStep] = []
    skipped: dict[str, str] = {}
    warnings: list[str] = []

    for broker in brokers:
        if not broker.enabled:
            skipped[broker.broker_id] = "broker_disabled"
            continue
        if not broker.allow_temporal:
            skipped[broker.broker_id] = "temporal_disabled_in_broker_profile"
            continue

        caps = broker.capabilities
        if broker.vendor == BrokerVendor.ORION_V2:
            if not broker.temporal_base_url:
                skipped[broker.broker_id] = "quantumleap_temporal_base_url_not_configured"
                continue
            notes: list[str] = ["routed_via_quantumleap_v2"]
            if query.aggr_period_duration and query.aggr_period_duration not in (
                "PT1S",
                "PT1M",
                "PT1H",
                "P1D",
            ):
                skipped[broker.broker_id] = "quantumleap_unsupported_aggr_period"
                continue
            steps.append(
                QueryPlanStep(
                    target_id=broker.broker_id,
                    target_kind=QueryTargetKind.TEMPORAL_QUANTUMLEAP,
                    tenant=query.tenant,
                    capabilities_used=("temporal_api",),
                    notes=tuple(notes),
                )
            )
            continue

        if caps.temporal_api == CapabilitySupport.UNSUPPORTED:
            skipped[broker.broker_id] = "native_temporal_api_unsupported"
            continue

        used = ["temporal_api"]
        notes = []
        if caps.temporal_api == CapabilitySupport.NOT_TESTED:
            notes.append("temporal_capability_not_probed_optimistic")
        if query.aggr_methods:
            used.append("aggregatedValues")
        steps.append(
            QueryPlanStep(
                target_id=broker.broker_id,
                target_kind=QueryTargetKind.TEMPORAL_NATIVE,
                tenant=query.tenant,
                capabilities_used=tuple(used),
                notes=tuple(notes),
            )
        )

    if not steps and brokers:
        warnings.append("No eligible temporal data source available for this query.")

    return QueryPlan(
        operation="temporal_query",
        steps=tuple(steps),
        skipped_targets=skipped,
        warnings=tuple(warnings),
        fallback_applied=False,
    )
