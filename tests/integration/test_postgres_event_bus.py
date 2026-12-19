"""Live PostgreSQL 17 tests for PostgresDurableEventBus cross-replica delivery, checkpoints, DLQ."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from contextbridge.adapters.outbound.postgres import PostgresDurableEventBus
from contextbridge.domain import EventEnvelope

RUN_LIVE = os.environ.get("CONTEXTBRIDGE_RUN_LIVE_INTEGRATION") == "1"
PG_URL = os.environ.get(
    "CONTEXTBRIDGE_TEST_DATABASE_URL",
    "postgresql+asyncpg://contextbridge:contextbridge_dev_pw@127.0.0.1:15432/contextbridge",
)

pytestmark = pytest.mark.skipif(
    not RUN_LIVE,
    reason="Set CONTEXTBRIDGE_RUN_LIVE_INTEGRATION=1 with Postgres 17 running.",
)


async def test_postgres_durable_event_bus_cross_replica_recovery_and_dlq() -> None:
    engine = create_async_engine(PG_URL, echo=False)
    try:
        sf: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False)
        replica_a = PostgresDurableEventBus(sf, database_url=PG_URL, worker_id="replica-a")
        replica_b = PostgresDurableEventBus(sf, database_url=PG_URL, worker_id="replica-b")

        await replica_a.start()
        await replica_b.start()
        try:
            baseline_seq = await replica_b.latest_sequence()

            ev_cross_id = f"ev-cross-{uuid.uuid4().hex[:10]}"
            ev_cross = EventEnvelope(
                event_id=ev_cross_id,
                installation_id="inst-pg-bus",
                topic="broker.notifications.scorpio-1",
                tenant="eu-de",
                payload={"broker_id": "scorpio-1", "entity": "urn:ngsi-ld:Air:1"},
                created_at=datetime.now(UTC),
            )
            seq_a = await replica_a.publish(ev_cross)
            # Idempotent re-publish returns identical seq_id
            assert await replica_a.publish(ev_cross) == seq_a

            # Replica B wakes up via PostgreSQL LISTEN/NOTIFY and receives exact envelope
            woke = await replica_b.wait_for_notification(timeout_seconds=3.0)
            assert woke is True
            broadcast = await replica_b.poll_broadcast(
                baseline_seq, topic_prefix="broker.notifications.", limit=20
            )
            assert any(e.event_id == ev_cross_id and e.tenant == "eu-de" for e in broadcast)

            # Competing consumer ack + restart durability
            batch_b = await replica_b.consume_batch(
                "worker-group-main", topic_prefix="broker.notifications.", limit=20
            )
            assert any(e.event_id == ev_cross_id for e in batch_b)
            assert await replica_b.ack("worker-group-main", event_id=ev_cross_id) is True
            # Duplicate ack is idempotent False
            assert await replica_b.ack("worker-group-main", event_id=ev_cross_id) is False

            # Simulate DLQ escalation -> tenant isolation -> operator replay -> delivery
            ev_dlq_id = f"ev-dlq-{uuid.uuid4().hex[:10]}"
            await replica_a.publish(
                EventEnvelope(
                    event_id=ev_dlq_id,
                    installation_id="inst-pg-bus",
                    topic="broker.notifications.dlq-test",
                    tenant="eu-north",
                    payload={"broker_id": "dlq-test"},
                    created_at=datetime.now(UTC),
                )
            )
            claimed_1 = await replica_a.consume_batch(
                "worker-dlq-test", topic_prefix="broker.notifications.dlq-test", limit=5
            )
            assert any(e.event_id == ev_dlq_id for e in claimed_1)
            assert (
                await replica_a.nack(
                    "worker-dlq-test",
                    event_id=ev_dlq_id,
                    error="simulated failure 1",
                    retry_delay_seconds=0,
                    max_attempts=2,
                )
                is False
            )
            claimed_2 = await replica_b.consume_batch(
                "worker-dlq-test", topic_prefix="broker.notifications.dlq-test", limit=5
            )
            assert any(e.event_id == ev_dlq_id for e in claimed_2)
            assert (
                await replica_b.nack(
                    "worker-dlq-test",
                    event_id=ev_dlq_id,
                    error="simulated failure 2",
                    retry_delay_seconds=0,
                    max_attempts=2,
                )
                is True
            )

            # Tenant / installation isolation on DLQ inspection
            assert await replica_a.list_dead_letters("other-inst") == []
            assert (
                await replica_a.list_dead_letters("inst-pg-bus", allowed_tenants=("eu-south",))
                == []
            )
            dlq_items = await replica_a.list_dead_letters(
                "inst-pg-bus", allowed_tenants=("eu-north",)
            )
            assert any(d.event_id == ev_dlq_id and d.attempt_count == 2 for d in dlq_items)

            # Replay and verify fresh replica C consumes recovered event cleanly
            assert not await replica_b.replay_dead_letter("other-inst", event_id=ev_dlq_id)
            assert (
                await replica_b.replay_dead_letter(
                    "inst-pg-bus", event_id=ev_dlq_id, allowed_tenants=("eu-north",)
                )
                is True
            )
            replica_c = PostgresDurableEventBus(sf, database_url=PG_URL, worker_id="replica-c")
            await replica_c.start()
            try:
                recovered = await replica_c.consume_batch(
                    "worker-dlq-test", topic_prefix="broker.notifications.dlq-test", limit=5
                )
                assert any(e.event_id == ev_dlq_id for e in recovered)
                assert await replica_c.ack("worker-dlq-test", event_id=ev_dlq_id) is True
            finally:
                await replica_c.stop()
        finally:
            await replica_a.stop()
            await replica_b.stop()
    finally:
        await engine.dispose()
