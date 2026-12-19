"""NGSI-LD entity query contracts, GeoJSON validation, and bounded result models."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from contextbridge.domain.errors import DomainError, ErrorCode

HARD_MAX_LIMIT = 100
DEFAULT_LIMIT = 20
UNFILTERED_MAX_LIMIT = 20
MAX_TEMPORAL_LAST_N = 1000
DEFAULT_MAX_RESPONSE_BYTES = 262_144  # 256 KiB
HARD_MAX_RESPONSE_BYTES = 1_048_576  # 1 MiB


class ProjectionFormat(StrEnum):
    """Supported NGSI-LD entity response representations."""

    CONCISE = "concise"
    KEY_VALUES = "keyValues"
    NORMALIZED = "normalized"
    GEOJSON = "geojson"


class TemporalRelation(StrEnum):
    """ETSI NGSI-LD temporal relationship operators."""

    BEFORE = "before"
    AFTER = "after"
    BETWEEN = "between"


class AggregationMethod(StrEnum):
    """ETSI NGSI-LD temporal aggregatedValues methods."""

    TOTAL_COUNT = "totalCount"
    DISTINCT_COUNT = "distinctCount"
    SUM = "sum"
    AVG = "avg"
    MIN = "min"
    MAX = "max"
    STDDEV = "stddev"
    SUMSQ = "sumsq"


def _validate_iso_timestamp(value: str, *, field_name: str) -> None:
    try:
        datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise DomainError(
            code=ErrorCode.VALIDATION_FAILED,
            message=f"{field_name} must be a valid ISO-8601 timestamp.",
            http_status=400,
        ) from exc


def _validate_common_query_bounds(
    *,
    broker_id: str,
    limit: int,
    offset: int,
    max_response_bytes: int,
    georel: str | None,
    geometry: str | None,
    coordinates: str | None,
) -> None:
    if not broker_id.strip():
        raise DomainError(
            code=ErrorCode.VALIDATION_FAILED,
            message="broker_id is required.",
            http_status=400,
        )
    if not (1 <= limit <= HARD_MAX_LIMIT):
        raise DomainError(
            code=ErrorCode.VALIDATION_FAILED,
            message=f"limit must be between 1 and {HARD_MAX_LIMIT}.",
            http_status=400,
        )
    if offset < 0:
        raise DomainError(
            code=ErrorCode.VALIDATION_FAILED,
            message="offset must be >= 0.",
            http_status=400,
        )
    if not (1024 <= max_response_bytes <= HARD_MAX_RESPONSE_BYTES):
        raise DomainError(
            code=ErrorCode.VALIDATION_FAILED,
            message=f"max_response_bytes must be between 1024 and {HARD_MAX_RESPONSE_BYTES}.",
            http_status=400,
        )
    if any(x is not None for x in (georel, geometry, coordinates)):
        if not (georel and geometry and coordinates):
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message="georel, geometry, and coordinates must all be provided together.",
                http_status=400,
            )


def validate_lon_lat_pair(lon: float, lat: float) -> None:
    """Validate GeoJSON [longitude, latitude] ordering bounds."""
    if not (-180.0 <= lon <= 180.0):
        raise DomainError(
            code=ErrorCode.VALIDATION_FAILED,
            message="Longitude must be between -180 and 180 (GeoJSON uses [longitude, latitude]).",
            http_status=400,
        )
    if not (-90.0 <= lat <= 90.0):
        raise DomainError(
            code=ErrorCode.VALIDATION_FAILED,
            message="Latitude must be between -90 and 90 (GeoJSON uses [longitude, latitude]).",
            http_status=400,
        )


@dataclass(frozen=True)
class EntityQuery:
    """Validated, bounded read-only NGSI-LD entity query."""

    broker_id: str
    tenant: str | None = None
    entity_type: str | None = None
    id_pattern: str | None = None
    q: str | None = None
    scope_q: str | None = None
    georel: str | None = None
    geometry: str | None = None
    coordinates: str | None = None
    pick: tuple[str, ...] = ()
    omit: tuple[str, ...] = ()
    projection: ProjectionFormat = ProjectionFormat.CONCISE
    limit: int = DEFAULT_LIMIT
    offset: int = 0
    include_count: bool = True
    max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES

    def __post_init__(self) -> None:
        _validate_common_query_bounds(
            broker_id=self.broker_id,
            limit=self.limit,
            offset=self.offset,
            max_response_bytes=self.max_response_bytes,
            georel=self.georel,
            geometry=self.geometry,
            coordinates=self.coordinates,
        )
        if self.pick and self.omit:
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message="pick and omit cannot be specified simultaneously.",
                http_status=400,
            )
        has_filter = any(
            x is not None and x.strip() != ""
            for x in (self.entity_type, self.id_pattern, self.q, self.scope_q, self.georel)
        )
        if not has_filter and self.limit > UNFILTERED_MAX_LIMIT:
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message=(
                    f"Queries without type/q/idPattern/scopeQ/georel are capped at "
                    f"limit <= {UNFILTERED_MAX_LIMIT}."
                ),
                http_status=400,
            )


@dataclass(frozen=True)
class TemporalEntityQuery:
    """Validated, bounded read-only NGSI-LD temporal entity / time-series query."""

    broker_id: str
    tenant: str | None = None
    entity_id: str | None = None
    entity_type: str | None = None
    id_pattern: str | None = None
    attrs: tuple[str, ...] = ()
    q: str | None = None
    scope_q: str | None = None
    georel: str | None = None
    geometry: str | None = None
    coordinates: str | None = None
    timerel: TemporalRelation | None = None
    time_at: str | None = None
    end_time_at: str | None = None
    timeproperty: str | None = None
    last_n: int | None = None
    aggr_methods: tuple[AggregationMethod, ...] = ()
    aggr_period_duration: str | None = None
    limit: int = DEFAULT_LIMIT
    offset: int = 0
    include_count: bool = True
    max_response_bytes: int = DEFAULT_MAX_RESPONSE_BYTES

    def __post_init__(self) -> None:
        _validate_common_query_bounds(
            broker_id=self.broker_id,
            limit=self.limit,
            offset=self.offset,
            max_response_bytes=self.max_response_bytes,
            georel=self.georel,
            geometry=self.geometry,
            coordinates=self.coordinates,
        )
        if self.entity_id is None and not any(
            (
                bool(self.entity_type and self.entity_type.strip()),
                bool(self.attrs),
                bool(self.q and self.q.strip()),
                bool(self.georel and self.georel.strip()),
                self.timerel is not None,
            )
        ):
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message=(
                    "Temporal collection queries require at least one of "
                    "entity_id, entity_type, attrs, q, georel, or timerel."
                ),
                http_status=400,
            )
        if self.timerel is not None:
            if not (self.time_at and self.time_at.strip()):
                raise DomainError(
                    code=ErrorCode.VALIDATION_FAILED,
                    message="time_at is required when timerel is specified.",
                    http_status=400,
                )
            _validate_iso_timestamp(self.time_at, field_name="time_at")
            if self.timerel == TemporalRelation.BETWEEN:
                if not (self.end_time_at and self.end_time_at.strip()):
                    raise DomainError(
                        code=ErrorCode.VALIDATION_FAILED,
                        message="end_time_at is required when timerel='between'.",
                        http_status=400,
                    )
                _validate_iso_timestamp(self.end_time_at, field_name="end_time_at")
            elif self.end_time_at is not None:
                raise DomainError(
                    code=ErrorCode.VALIDATION_FAILED,
                    message="end_time_at is only valid when timerel='between'.",
                    http_status=400,
                )
        elif self.time_at is not None or self.end_time_at is not None:
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message="timerel is required when time_at or end_time_at is specified.",
                http_status=400,
            )
        if self.last_n is not None and not (1 <= self.last_n <= MAX_TEMPORAL_LAST_N):
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message=f"last_n must be between 1 and {MAX_TEMPORAL_LAST_N}.",
                http_status=400,
            )
        if self.aggr_period_duration is not None:
            if not self.aggr_methods:
                raise DomainError(
                    code=ErrorCode.VALIDATION_FAILED,
                    message="aggr_methods must be specified when aggr_period_duration is set.",
                    http_status=400,
                )
            dur = self.aggr_period_duration.strip()
            if not dur.startswith("P") or len(dur) < 2:
                raise DomainError(
                    code=ErrorCode.VALIDATION_FAILED,
                    message="aggr_period_duration must be a valid ISO-8601 duration (e.g. PT1H).",
                    http_status=400,
                )


@dataclass(frozen=True)
class EntityResultPage:
    """Bounded result envelope returned by broker read queries."""

    entities: tuple[dict[str, object], ...]
    returned_count: int
    total_count: int | None
    offset: int
    limit: int
    has_more: bool
    truncated: bool = False
    truncation_reason: str | None = None


def _validate_bounded_json_dict(obj: Any, *, field_name: str, max_bytes: int) -> None:
    if not isinstance(obj, dict) or not obj:
        raise DomainError(
            code=ErrorCode.VALIDATION_FAILED,
            message=f"{field_name} must be a non-empty JSON object.",
            http_status=400,
        )
    encoded = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) > max_bytes:
        raise DomainError(
            code=ErrorCode.VALIDATION_FAILED,
            message=f"{field_name} exceeds maximum payload size of {max_bytes} bytes.",
            http_status=400,
        )


@dataclass(frozen=True)
class EntityWriteCommand:
    """Governed NGSI-LD / NGSI-v2 entity creation or upsert command."""

    broker_id: str
    entity: dict[str, Any]
    tenant: str | None = None
    context_urls: tuple[str, ...] = ()
    confirm: bool = False
    approval_id: str | None = None
    max_payload_bytes: int = DEFAULT_MAX_RESPONSE_BYTES

    def __post_init__(self) -> None:
        if not self.broker_id.strip():
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message="broker_id is required.",
                http_status=400,
            )
        _validate_bounded_json_dict(
            self.entity, field_name="entity", max_bytes=self.max_payload_bytes
        )
        entity_id = self.entity.get("id")
        entity_type = self.entity.get("type")
        if not isinstance(entity_id, str) or not entity_id.strip():
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message="entity.id must be a non-empty string.",
                http_status=400,
            )
        if not isinstance(entity_type, str) or not entity_type.strip():
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message="entity.type must be a non-empty string.",
                http_status=400,
            )


@dataclass(frozen=True)
class EntityPatchCommand:
    """Governed attribute partial-update command for an existing entity."""

    broker_id: str
    entity_id: str
    attributes: dict[str, Any]
    tenant: str | None = None
    context_urls: tuple[str, ...] = ()
    confirm: bool = False
    approval_id: str | None = None
    max_payload_bytes: int = DEFAULT_MAX_RESPONSE_BYTES

    def __post_init__(self) -> None:
        if not self.broker_id.strip() or not self.entity_id.strip():
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message="broker_id and entity_id are required.",
                http_status=400,
            )
        _validate_bounded_json_dict(
            self.attributes, field_name="attributes", max_bytes=self.max_payload_bytes
        )


@dataclass(frozen=True)
class SubscriptionCreateCommand:
    """Governed broker subscription creation command."""

    broker_id: str
    subscription: dict[str, Any]
    tenant: str | None = None
    context_urls: tuple[str, ...] = ()
    confirm: bool = False
    approval_id: str | None = None
    max_payload_bytes: int = DEFAULT_MAX_RESPONSE_BYTES

    def __post_init__(self) -> None:
        if not self.broker_id.strip():
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message="broker_id is required.",
                http_status=400,
            )
        _validate_bounded_json_dict(
            self.subscription, field_name="subscription", max_bytes=self.max_payload_bytes
        )
        has_entities = bool(self.subscription.get("entities")) or bool(
            isinstance(self.subscription.get("subject"), dict)
            and self.subscription["subject"].get("entities")
        )
        if not has_entities:
            raise DomainError(
                code=ErrorCode.VALIDATION_FAILED,
                message=(
                    "subscription must target at least one entity/type in "
                    "'entities' or 'subject.entities'."
                ),
                http_status=400,
            )


@dataclass(frozen=True)
class BrokerNotificationEvent:
    """Normalized incoming FIWARE broker subscription webhook notification."""

    event_id: str
    installation_id: str
    broker_id: str
    tenant: str | None
    subscription_id: str | None
    notified_at: datetime
    entity_ids: tuple[str, ...]
    entity_types: tuple[str, ...]
    payload: dict[str, Any]
    received_at: datetime
