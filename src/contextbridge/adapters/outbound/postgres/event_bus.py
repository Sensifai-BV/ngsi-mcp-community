"""Durable multi-replica EventBusPort implementations (PostgreSQL Outbox + InMemory)."""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg
from sqlalchemy import func, or_, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from contextbridge.adapters.outbound.postgres.models import (
    EventConsumerCheckpointRow,
    EventDeadLetterRow,
    EventOutboxRow,
)
from contextbridge.domain import DeadLetterEventRecord, EventEnvelope, EventStatus
from contextbridge.infrastructure.telemetry import METRICS, traced_span

_NOTIFY_CHANNEL = "contextbridge_events"


def _row_to_envelope(row: EventOutboxRow) -> EventEnvelope:
    return EventEnvelope(
        event_id=row.event_id,
        installation_id=row.installation_id,
        topic=row.topic,
        payload=dict(row.payload_json),
        created_at=row.created_at,
        tenant=row.tenant,
        partition_key=row.partition_key,
        seq_id=int(row.seq_id),
        attempt_count=int(row.attempt_count),
        status=EventStatus(row.status),
        last_error=row.last_error,
    )


def _to_asyncpg_dsn(sqlalchemy_url: str) -> str:
    if sqlalchemy_url.startswith("postgresql+asyncpg://"):
        return "postgresql://" + sqlalchemy_url[len("postgresql+asyncpg://") :]
    return sqlalchemy_url


class InMemoryEventBus:
    """In-memory EventBusPort matching PostgreSQL durable bus semantics for unit/STDIO use."""

    def __init__(self) -> None:
        self._events: list[EventEnvelope] = []
        self._by_id: dict[str, int] = {}
        self._checkpoints: set[tuple[str, str]] = set()
        self._claimed_until: dict[str, datetime] = {}
        self._available_at: dict[str, datetime] = {}
        self._dlq: dict[str, DeadLetterEventRecord] = {}
        self._notify_event = asyncio.Event()
        self._next_seq = 1

    async def start(self) -> None:
        return None

    async def stop(self) -> None:
        return None

    async def publish(self, envelope: EventEnvelope) -> int:
        with traced_span(
            "event_bus.publish",
            attributes={"backend": "in_memory", "event_id": envelope.event_id},
        ):
            if envelope.event_id in self._by_id:
                idx = self._by_id[envelope.event_id]
                return self._events[idx].seq_id
            seq = self._next_seq
            self._next_seq += 1
            stored = replace(envelope, seq_id=seq, status=EventStatus.PENDING)
            self._by_id[stored.event_id] = len(self._events)
            self._events.append(stored)
            self._available_at[stored.event_id] = datetime.now(UTC)
            METRICS.record_event_published(topic=envelope.topic)
            self._notify_event.set()
            return seq

    async def consume_batch(
        self,
        consumer_group: str,
        *,
        topic_prefix: str | None = None,
        limit: int = 50,
        lease_seconds: int = 30,
    ) -> list[EventEnvelope]:
        now = datetime.now(UTC)
        leased: list[EventEnvelope] = []
        for idx, ev in enumerate(self._events):
            if ev.status != EventStatus.PENDING:
                continue
            if (consumer_group, ev.event_id) in self._checkpoints:
                continue
            if topic_prefix and not ev.topic.startswith(topic_prefix):
                continue
            avail = self._available_at.get(ev.event_id, now)
            claimed = self._claimed_until.get(ev.event_id)
            if avail > now or (claimed is not None and claimed > now):
                continue
            self._claimed_until[ev.event_id] = now + timedelta(seconds=lease_seconds)
            leased.append(self._events[idx])
            if len(leased) >= limit:
                break
        return leased

    async def ack(self, consumer_group: str, *, event_id: str) -> bool:
        key = (consumer_group, event_id)
        if key in self._checkpoints:
            return False
        self._checkpoints.add(key)
        idx = self._by_id.get(event_id)
        if idx is not None:
            self._events[idx] = replace(self._events[idx], status=EventStatus.DELIVERED)
        self._claimed_until.pop(event_id, None)
        return True

    async def nack(
        self,
        consumer_group: str,
        *,
        event_id: str,
        error: str,
        retry_delay_seconds: int = 5,
        max_attempts: int = 5,
    ) -> bool:
        del consumer_group
        idx = self._by_id.get(event_id)
        if idx is None:
            return False
        now = datetime.now(UTC)
        ev = self._events[idx]
        next_attempts = ev.attempt_count + 1
        self._claimed_until.pop(event_id, None)
        if next_attempts >= max_attempts:
            self._events[idx] = replace(
                ev,
                attempt_count=next_attempts,
                status=EventStatus.DEAD_LETTER,
                last_error=error,
            )
            self._dlq[event_id] = DeadLetterEventRecord(
                event_id=ev.event_id,
                seq_id=ev.seq_id,
                installation_id=ev.installation_id,
                topic=ev.topic,
                tenant=ev.tenant,
                payload=dict(ev.payload),
                error_message=error,
                attempt_count=next_attempts,
                failed_at=now,
            )
            return True
        delay = min(300, retry_delay_seconds * (2 ** max(0, next_attempts - 1)))
        self._available_at[event_id] = now + timedelta(seconds=delay)
        self._events[idx] = replace(ev, attempt_count=next_attempts, last_error=error)
        return False

    async def poll_broadcast(
        self,
        since_seq: int,
        *,
        topic_prefix: str | None = None,
        limit: int = 100,
    ) -> list[EventEnvelope]:
        out = [
            ev
            for ev in self._events
            if ev.seq_id > since_seq and (not topic_prefix or ev.topic.startswith(topic_prefix))
        ]
        return out[:limit]

    async def latest_sequence(self) -> int:
        return self._events[-1].seq_id if self._events else 0

    async def wait_for_notification(self, timeout_seconds: float = 2.0) -> bool:
        try:
            await asyncio.wait_for(self._notify_event.wait(), timeout=timeout_seconds)
            self._notify_event.clear()
            return True
        except TimeoutError:
            return False

    async def list_dead_letters(
        self,
        installation_id: str,
        *,
        allowed_tenants: tuple[str, ...] = (),
        limit: int = 50,
    ) -> list[DeadLetterEventRecord]:
        items = [
            rec
            for rec in self._dlq.values()
            if rec.installation_id == installation_id
            and (not allowed_tenants or rec.tenant in allowed_tenants)
        ]
        items.sort(key=lambda r: r.failed_at, reverse=True)
        return items[:limit]

    async def replay_dead_letter(
        self,
        installation_id: str,
        *,
        event_id: str,
        allowed_tenants: tuple[str, ...] = (),
    ) -> bool:
        rec = self._dlq.get(event_id)
        if rec is None or rec.installation_id != installation_id:
            return False
        if allowed_tenants and rec.tenant not in allowed_tenants:
            return False
        now = datetime.now(UTC)
        self._dlq[event_id] = replace(rec, replayed_at=now)
        idx = self._by_id.get(event_id)
        if idx is not None:
            self._events[idx] = replace(
                self._events[idx],
                status=EventStatus.PENDING,
                attempt_count=0,
                last_error=None,
            )
            self._available_at[event_id] = now
        self._notify_event.set()
        return True

    async def pending_count(self) -> int:
        return sum(1 for ev in self._events if ev.status == EventStatus.PENDING)


class PostgresDurableEventBus:
    """PostgreSQL Transactional Outbox + LISTEN/NOTIFY + Checkpoints + DLQ EventBusPort."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        database_url: str,
        worker_id: str = "replica",
    ) -> None:
        self._sf = session_factory
        self._dsn = _to_asyncpg_dsn(database_url)
        self._worker_id = worker_id
        self._notify_event = asyncio.Event()
        self._listen_task: asyncio.Task[None] | None = None
        self._stopping = False

    def _on_pg_notify(
        self,
        _conn: Any,
        _pid: int,
        _channel: str,
        _payload: str,
    ) -> None:
        self._notify_event.set()

    async def _listener_loop(self) -> None:
        while not self._stopping:
            conn: asyncpg.Connection | None = None
            try:
                conn = await asyncpg.connect(self._dsn)
                await conn.add_listener(_NOTIFY_CHANNEL, self._on_pg_notify)
                while not self._stopping:
                    await asyncio.sleep(1.0)
                    await conn.execute("SELECT 1")
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(1.0)
            finally:
                if conn is not None:
                    with contextlib.suppress(Exception):
                        await conn.remove_listener(_NOTIFY_CHANNEL, self._on_pg_notify)
                        await conn.close()

    async def start(self) -> None:
        self._stopping = False
        if self._listen_task is None or self._listen_task.done():
            self._listen_task = asyncio.create_task(self._listener_loop())

    async def stop(self) -> None:
        self._stopping = True
        if self._listen_task is not None:
            self._listen_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._listen_task
            self._listen_task = None

    async def publish(self, envelope: EventEnvelope) -> int:
        now = datetime.now(UTC)
        with traced_span(
            "event_bus.publish",
            attributes={"backend": "postgres", "event_id": envelope.event_id},
        ):
            async with self._sf() as session:
                stmt = (
                    pg_insert(EventOutboxRow)
                    .values(
                        event_id=envelope.event_id,
                        installation_id=envelope.installation_id,
                        topic=envelope.topic,
                        partition_key=envelope.partition_key,
                        tenant=envelope.tenant,
                        payload_json=envelope.payload,
                        status=EventStatus.PENDING.value,
                        attempt_count=0,
                        available_at=now,
                        created_at=envelope.created_at,
                    )
                    .on_conflict_do_nothing(index_elements=["event_id"])
                    .returning(EventOutboxRow.seq_id)
                )
                res = await session.execute(stmt)
                seq = res.scalar_one_or_none()
                if seq is None:
                    existing = await session.execute(
                        select(EventOutboxRow.seq_id).where(
                            EventOutboxRow.event_id == envelope.event_id
                        )
                    )
                    seq = existing.scalar_one()
                    await session.commit()
                    return int(seq)
                await session.execute(
                    text("SELECT pg_notify(:channel, :payload)"),
                    {"channel": _NOTIFY_CHANNEL, "payload": f"{int(seq)}:{envelope.topic}"},
                )
                await session.commit()
                METRICS.record_event_published(topic=envelope.topic)
                return int(seq)

    async def consume_batch(
        self,
        consumer_group: str,
        *,
        topic_prefix: str | None = None,
        limit: int = 50,
        lease_seconds: int = 30,
    ) -> list[EventEnvelope]:
        now = datetime.now(UTC)
        lease_until = now + timedelta(seconds=lease_seconds)
        async with self._sf() as session:
            ckpt_exists = (
                select(EventConsumerCheckpointRow.event_id)
                .where(
                    EventConsumerCheckpointRow.consumer_group == consumer_group,
                    EventConsumerCheckpointRow.event_id == EventOutboxRow.event_id,
                )
                .exists()
            )
            stmt = (
                select(EventOutboxRow)
                .where(
                    EventOutboxRow.status == EventStatus.PENDING.value,
                    EventOutboxRow.available_at <= now,
                    or_(
                        EventOutboxRow.claimed_until.is_(None),
                        EventOutboxRow.claimed_until <= now,
                    ),
                    ~ckpt_exists,
                )
                .order_by(EventOutboxRow.seq_id.asc())
                .limit(limit)
                .with_for_update(skip_locked=True)
            )
            if topic_prefix:
                stmt = stmt.where(EventOutboxRow.topic.startswith(topic_prefix))
            rows = (await session.execute(stmt)).scalars().all()
            envelopes: list[EventEnvelope] = []
            for row in rows:
                row.claimed_by = self._worker_id
                row.claimed_until = lease_until
                envelopes.append(_row_to_envelope(row))
            await session.commit()
            return envelopes

    async def ack(self, consumer_group: str, *, event_id: str) -> bool:
        now = datetime.now(UTC)
        async with self._sf() as session:
            row = (
                await session.execute(
                    select(EventOutboxRow).where(EventOutboxRow.event_id == event_id)
                )
            ).scalar_one_or_none()
            seq = int(row.seq_id) if row is not None else 0
            stmt = (
                pg_insert(EventConsumerCheckpointRow)
                .values(
                    consumer_group=consumer_group,
                    event_id=event_id,
                    seq_id=seq,
                    processed_at=now,
                )
                .on_conflict_do_nothing(index_elements=["consumer_group", "event_id"])
            )
            result = await session.execute(stmt)
            if row is not None:
                row.status = EventStatus.DELIVERED.value
                row.claimed_until = None
            await session.commit()
            return bool(getattr(result, "rowcount", 0))

    async def nack(
        self,
        consumer_group: str,
        *,
        event_id: str,
        error: str,
        retry_delay_seconds: int = 5,
        max_attempts: int = 5,
    ) -> bool:
        del consumer_group
        now = datetime.now(UTC)
        async with self._sf() as session:
            row = (
                await session.execute(
                    select(EventOutboxRow).where(EventOutboxRow.event_id == event_id)
                )
            ).scalar_one_or_none()
            if row is None:
                return False
            next_attempts = int(row.attempt_count) + 1
            row.attempt_count = next_attempts
            row.claimed_until = None
            row.last_error = error[:2000]
            if next_attempts >= max_attempts:
                row.status = EventStatus.DEAD_LETTER.value
                dlq_stmt = (
                    pg_insert(EventDeadLetterRow)
                    .values(
                        event_id=row.event_id,
                        seq_id=int(row.seq_id),
                        installation_id=row.installation_id,
                        topic=row.topic,
                        tenant=row.tenant,
                        payload_json=row.payload_json,
                        error_message=error[:2000],
                        attempt_count=next_attempts,
                        failed_at=now,
                    )
                    .on_conflict_do_update(
                        index_elements=["event_id"],
                        set_={
                            "error_message": error[:2000],
                            "attempt_count": next_attempts,
                            "failed_at": now,
                            "replayed_at": None,
                        },
                    )
                )
                await session.execute(dlq_stmt)
                await session.commit()
                return True
            delay = min(300, retry_delay_seconds * (2 ** max(0, next_attempts - 1)))
            row.available_at = now + timedelta(seconds=delay)
            await session.commit()
            return False

    async def poll_broadcast(
        self,
        since_seq: int,
        *,
        topic_prefix: str | None = None,
        limit: int = 100,
    ) -> list[EventEnvelope]:
        async with self._sf() as session:
            stmt = (
                select(EventOutboxRow)
                .where(EventOutboxRow.seq_id > since_seq)
                .order_by(EventOutboxRow.seq_id.asc())
                .limit(limit)
            )
            if topic_prefix:
                stmt = stmt.where(EventOutboxRow.topic.startswith(topic_prefix))
            rows = (await session.execute(stmt)).scalars().all()
            return [_row_to_envelope(r) for r in rows]

    async def latest_sequence(self) -> int:
        async with self._sf() as session:
            val = (await session.execute(select(func.max(EventOutboxRow.seq_id)))).scalar_one()
            return int(val or 0)

    async def wait_for_notification(self, timeout_seconds: float = 2.0) -> bool:
        try:
            await asyncio.wait_for(self._notify_event.wait(), timeout=timeout_seconds)
            self._notify_event.clear()
            return True
        except TimeoutError:
            return False

    async def list_dead_letters(
        self,
        installation_id: str,
        *,
        allowed_tenants: tuple[str, ...] = (),
        limit: int = 50,
    ) -> list[DeadLetterEventRecord]:
        async with self._sf() as session:
            stmt = (
                select(EventDeadLetterRow)
                .where(EventDeadLetterRow.installation_id == installation_id)
                .order_by(EventDeadLetterRow.failed_at.desc())
                .limit(limit)
            )
            if allowed_tenants:
                stmt = stmt.where(EventDeadLetterRow.tenant.in_(allowed_tenants))
            rows = (await session.execute(stmt)).scalars().all()
            return [
                DeadLetterEventRecord(
                    event_id=r.event_id,
                    seq_id=int(r.seq_id),
                    installation_id=r.installation_id,
                    topic=r.topic,
                    tenant=r.tenant,
                    payload=dict(r.payload_json),
                    error_message=r.error_message,
                    attempt_count=int(r.attempt_count),
                    failed_at=r.failed_at,
                    replayed_at=r.replayed_at,
                )
                for r in rows
            ]

    async def replay_dead_letter(
        self,
        installation_id: str,
        *,
        event_id: str,
        allowed_tenants: tuple[str, ...] = (),
    ) -> bool:
        now = datetime.now(UTC)
        async with self._sf() as session:
            dlq_row = (
                await session.execute(
                    select(EventDeadLetterRow).where(
                        EventDeadLetterRow.event_id == event_id,
                        EventDeadLetterRow.installation_id == installation_id,
                    )
                )
            ).scalar_one_or_none()
            if dlq_row is None:
                return False
            if allowed_tenants and dlq_row.tenant not in allowed_tenants:
                return False
            outbox_row = (
                await session.execute(
                    select(EventOutboxRow).where(EventOutboxRow.event_id == event_id)
                )
            ).scalar_one_or_none()
            if outbox_row is None:
                return False
            outbox_row.status = EventStatus.PENDING.value
            outbox_row.attempt_count = 0
            outbox_row.last_error = None
            outbox_row.available_at = now
            outbox_row.claimed_until = None
            dlq_row.replayed_at = now
            await session.execute(
                text("SELECT pg_notify(:channel, :payload)"),
                {
                    "channel": _NOTIFY_CHANNEL,
                    "payload": f"{int(outbox_row.seq_id)}:{outbox_row.topic}",
                },
            )
            await session.commit()
            return True

    async def pending_count(self) -> int:
        async with self._sf() as session:
            val = (
                await session.execute(
                    select(func.count())
                    .select_from(EventOutboxRow)
                    .where(EventOutboxRow.status == EventStatus.PENDING.value)
                )
            ).scalar_one()
            return int(val or 0)
