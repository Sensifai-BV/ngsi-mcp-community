"""Pure domain models for durable distributed event publishing, checkpoints, and DLQ."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any


class EventStatus(StrEnum):
    """Durable lifecycle state of an outbox event."""

    PENDING = "pending"
    DELIVERED = "delivered"
    DEAD_LETTER = "dead_letter"


@dataclass(frozen=True)
class EventEnvelope:
    """Normalized immutable event envelope routed through EventBusPort."""

    event_id: str
    installation_id: str
    topic: str
    payload: dict[str, Any]
    created_at: datetime
    tenant: str | None = None
    partition_key: str | None = None
    seq_id: int = 0
    attempt_count: int = 0
    status: EventStatus = EventStatus.PENDING
    last_error: str | None = None

    def __post_init__(self) -> None:
        if not self.event_id.strip():
            raise ValueError("event_id must be non-empty.")
        if not self.installation_id.strip():
            raise ValueError("installation_id must be non-empty.")
        if not self.topic.strip():
            raise ValueError("topic must be non-empty.")


@dataclass(frozen=True)
class ConsumerCheckpoint:
    """Idempotent processing watermark recorded per consumer group and event."""

    consumer_group: str
    event_id: str
    seq_id: int
    processed_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True)
class DeadLetterEventRecord:
    """Inspectable dead-letter record after retry exhaustion."""

    event_id: str
    seq_id: int
    installation_id: str
    topic: str
    tenant: str | None
    payload: dict[str, Any]
    error_message: str
    attempt_count: int
    failed_at: datetime
    replayed_at: datetime | None = None
