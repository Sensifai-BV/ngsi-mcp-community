"""Unit tests for EventEnvelope validation and InMemoryEventBus durable semantics."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from contextbridge.adapters.outbound.postgres import InMemoryEventBus
from contextbridge.domain import BrokerVendor, EventEnvelope, EventStatus


def test_event_envelope_validation() -> None:
    with pytest.raises(ValueError):
        EventEnvelope(
            event_id="  ",
            installation_id="inst-1",
            topic="broker.notifications.b1",
            payload={},
            created_at=datetime.now(UTC),
        )


async def test_inmemory_event_bus_idempotency_retry_dlq_and_replay() -> None:
    bus = InMemoryEventBus()
    await bus.start()
    try:
        ev = EventEnvelope(
            event_id="ev-unit-1",
            installation_id="inst-a",
            topic="broker.notifications.b1",
            tenant="eu-de",
            payload={"entity_id": "urn:ngsi-ld:Sensor:1"},
            created_at=datetime.now(UTC),
        )
        seq1 = await bus.publish(ev)
        seq2 = await bus.publish(ev)
        assert seq1 == seq2 == 1

        claimed = await bus.consume_batch("group-1", limit=10)
        assert len(claimed) == 1
        assert claimed[0].event_id == "ev-unit-1"

        # Leased event is not double-claimed concurrently
        assert await bus.consume_batch("group-2", limit=10) == []

        # Attempt 1 fails -> retry scheduled
        moved = await bus.nack("group-1", event_id="ev-unit-1", error="timeout", max_attempts=2)
        assert moved is False

        # Simulate attempt 2 exhaustion via direct internal schedule advance not needed: zero delay
        bus._available_at["ev-unit-1"] = datetime.now(UTC)
        claimed2 = await bus.consume_batch("group-1", limit=10)
        assert len(claimed2) == 1
        moved2 = await bus.nack("group-1", event_id="ev-unit-1", error="broker 502", max_attempts=2)
        assert moved2 is True
        assert await bus.pending_count() == 0

        # Tenant-isolated DLQ listing
        assert await bus.list_dead_letters("inst-b") == []
        assert await bus.list_dead_letters("inst-a", allowed_tenants=("eu-fr",)) == []
        dlq = await bus.list_dead_letters("inst-a", allowed_tenants=("eu-de",))
        assert len(dlq) == 1
        assert dlq[0].error_message == "broker 502"

        # Replay restores pending event and delivers once
        assert not await bus.replay_dead_letter("inst-b", event_id="ev-unit-1")
        assert await bus.replay_dead_letter(
            "inst-a", event_id="ev-unit-1", allowed_tenants=("eu-de",)
        )
        reclaimed = await bus.consume_batch("group-1", limit=10)
        assert len(reclaimed) == 1
        assert reclaimed[0].status == EventStatus.PENDING
        assert await bus.ack("group-1", event_id="ev-unit-1") is True
        assert await bus.ack("group-1", event_id="ev-unit-1") is False
    finally:
        await bus.stop()


async def test_webhook_publishes_to_event_bus_and_dlq_api_endpoints(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    from contextbridge.adapters.inbound.http.api import create_http_router
    from contextbridge.adapters.inbound.http.app import create_asgi_app
    from contextbridge.adapters.inbound.http.session import (
        SESSION_COOKIE_NAME,
        InMemoryDashboardSessionManager,
    )
    from contextbridge.adapters.inbound.http.webhooks import create_webhook_router
    from contextbridge.adapters.inbound.mcp.server import create_mcp_server
    from contextbridge.adapters.outbound.postgres import InMemoryRepository
    from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter
    from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
    from contextbridge.application import ContextBridgeService
    from contextbridge.domain import BrokerProfile
    from contextbridge.infrastructure.logging import StructlogAuditAdapter

    monkeypatch.setenv("TEST_HOOK_SEC", "hook_sec_value_123")
    repo = InMemoryRepository()
    event_bus = InMemoryEventBus()
    sdm = OfflineSmartDataModelsAdapter()
    secret_store = EnvSecretStoreAdapter()
    service = ContextBridgeService(
        repository=repo,
        secret_store=secret_store,
        sdm_port=sdm,
        audit=StructlogAuditAdapter(),
        adapters={},
    )
    await repo.upsert_broker(
        BrokerProfile(
            broker_id="b-push-bus",
            installation_id="inst-dlq",
            display_name="Push Bus Broker",
            vendor=BrokerVendor.ORION_LD,
            base_url="https://orion.customer.eu",
            allowed_tenants=("eu-de",),
            allowed_context_urls=(),
            webhook_secret_ref="bearer-env://TEST_HOOK_SEC",
        )
    )
    session_mgr = InMemoryDashboardSessionManager(session_secret="z" * 40)
    _, cookie_val = await session_mgr.create_session(
        issuer="https://auth.sensifai.com/oidc",
        subject="op-dlq",
        installation_id="inst-dlq",
    )
    app = create_asgi_app(
        mcp_server=create_mcp_server(service=service, sdm_port=sdm, allow_stdio_local=True),
        http_router=create_http_router(
            service=service,
            repository=repo,
            secret_store=secret_store,
            adapters={},
            session_manager=session_mgr,
            oidc_adapter=None,
            public_app_url="https://ngsi-mcp.sensifai.com",
            mcp_public_url="https://ngsi-mcp.sensifai.com/mcp",
            allowed_origins=["https://ngsi-mcp.sensifai.com"],
            default_installation_id="inst-dlq",
            allow_local_http_brokers=False,
            event_bus=event_bus,
        ),
        webhook_router=create_webhook_router(
            repository=repo,
            default_installation_id="inst-dlq",
            event_bus=event_bus,
        ),
        allowed_hosts=["ngsi-mcp.sensifai.com"],
        allowed_origins=["https://ngsi-mcp.sensifai.com"],
    )

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="https://ngsi-mcp.sensifai.com",
            cookies={SESSION_COOKIE_NAME: cookie_val},
        ) as client:
            hook_resp = await client.post(
                "/webhooks/brokers/b-push-bus",
                headers={
                    "x-contextbridge-webhook-secret": "hook_sec_value_123",
                    "ngsild-tenant": "eu-de",
                },
                json={
                    "id": "notif-ev-99",
                    "subscriptionId": "urn:ngsi-ld:Subscription:1",
                    "data": [{"id": "urn:ngsi-ld:Sensor:1", "type": "Sensor"}],
                },
            )
            assert hook_resp.status_code == 200
            claimed = await event_bus.consume_batch("dlq-worker", limit=5)
            assert len(claimed) == 1
            assert claimed[0].topic == "broker.notifications.b-push-bus"
            await event_bus.nack(
                "dlq-worker", event_id=claimed[0].event_id, error="fail-once", max_attempts=1
            )

            dlq_resp = await client.get("/api/v1/events/dead-letter")
            assert dlq_resp.status_code == 200
            assert len(dlq_resp.json()["dead_letters"]) == 1

            replay_resp = await client.post(
                f"/api/v1/events/dead-letter/{claimed[0].event_id}/replay",
                headers={"Origin": "https://ngsi-mcp.sensifai.com"},
            )
            assert replay_resp.status_code == 200
            assert replay_resp.json()["replayed"] is True
            assert await event_bus.pending_count() == 1
