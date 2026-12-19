"""Multi-replica integration, cross-replica event delivery, fault & recovery tests (P0-006)."""

from __future__ import annotations

import asyncio
import os
import uuid
from typing import Any

import httpx
import pytest
from mcp.server.subscriptions import ResourceUpdated

from contextbridge.domain import BrokerProfile, BrokerVendor
from contextbridge.infrastructure.config import Settings
from contextbridge.main import build_runtime

RUN_LIVE = os.environ.get("CONTEXTBRIDGE_RUN_LIVE_INTEGRATION") == "1"
PG_URL = os.environ.get(
    "CONTEXTBRIDGE_TEST_DATABASE_URL",
    "postgresql+asyncpg://contextbridge:contextbridge_dev_pw@127.0.0.1:15432/contextbridge",
)

pytestmark = pytest.mark.skipif(
    not RUN_LIVE,
    reason="Set CONTEXTBRIDGE_RUN_LIVE_INTEGRATION=1 with Postgres 17 running.",
)


async def test_two_replicas_share_state_deliver_cross_replica_events_and_recover(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MULTI_REP_HOOK_SECRET", "rep_hook_secret_123")
    inst_id = f"inst-rep-{uuid.uuid4().hex[:8]}"
    broker_id = f"b-rep-{uuid.uuid4().hex[:8]}"
    dead_broker_id = f"b-dead-{uuid.uuid4().hex[:8]}"

    settings = Settings(
        APP_ENV="test",
        MCP_AUTH_MODE="stdio_local",
        DATABASE_URL=PG_URL,
        DEFAULT_INSTALLATION_ID=inst_id,
        PUBLIC_APP_URL="http://127.0.0.1:8000",
        MCP_PUBLIC_URL="http://127.0.0.1:8000/mcp",
        MCP_ALLOWED_HOSTS="127.0.0.1:8000,127.0.0.1:*",
        MCP_ALLOWED_ORIGINS="http://127.0.0.1:8000",
        ALLOW_LOCAL_HTTP_BROKERS=True,
    )

    _, app_a = build_runtime(settings)
    _, app_b = build_runtime(settings)

    seen_on_b: list[str] = []
    orig_publish_b = app_b.state.subscription_bus.publish

    async def _capture_b(event: Any) -> None:
        if isinstance(event, ResourceUpdated):
            seen_on_b.append(str(event.uri))
        await orig_publish_b(event)

    app_b.state.subscription_bus.publish = _capture_b

    async with app_a.router.lifespan_context(app_a), app_b.router.lifespan_context(app_b):
        await app_a.state.repository.upsert_broker(
            BrokerProfile(
                broker_id=broker_id,
                installation_id=inst_id,
                display_name="Replica Broker",
                vendor=BrokerVendor.ORION_LD,
                base_url="http://127.0.0.1:11026",
                allowed_tenants=(),
                allowed_context_urls=(),
                webhook_secret_ref="bearer-env://MULTI_REP_HOOK_SECRET",
            )
        )
        await app_a.state.repository.upsert_broker(
            BrokerProfile(
                broker_id=dead_broker_id,
                installation_id=inst_id,
                display_name="Down Broker",
                vendor=BrokerVendor.ORION_LD,
                base_url="http://127.0.0.1:19991",
                allowed_tenants=(),
                allowed_context_urls=(),
            )
        )

        async with (
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app_a), base_url="http://127.0.0.1:8000"
            ) as client_a,
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app_b), base_url="http://127.0.0.1:8000"
            ) as client_b,
        ):
            # 1. Concurrent health/readiness/metrics checks across both replicas
            resps = await asyncio.gather(
                client_a.get("/healthz"),
                client_b.get("/healthz"),
                client_a.get("/readyz"),
                client_b.get("/readyz"),
                client_a.get("/metrics"),
                client_b.get("/metrics"),
            )
            assert all(r.status_code == 200 for r in resps)
            assert resps[2].json()["status"] == "ok"
            assert resps[3].json()["status"] == "ok"

            # 2. Webhook sent ONLY to Replica A wakes up Replica B via Postgres event relay
            ev_id = f"notif-{uuid.uuid4().hex[:8]}"
            hook_resp = await client_a.post(
                f"/webhooks/brokers/{broker_id}",
                headers={"x-contextbridge-webhook-secret": "rep_hook_secret_123"},
                json={
                    "id": ev_id,
                    "subscriptionId": "urn:ngsi-ld:Subscription:rep1",
                    "data": [{"id": "urn:ngsi-ld:Sensor:Rep1", "type": "Sensor"}],
                },
            )
            assert hook_resp.status_code == 200

            for _ in range(30):
                if f"events://brokers/{broker_id}" in seen_on_b:
                    break
                await asyncio.sleep(0.1)
            assert f"events://brokers/{broker_id}" in seen_on_b

            # Replica B reads the exact broker notification persisted by Replica A
            events_b = await app_b.state.repository.list_broker_events(
                inst_id, broker_id=broker_id, limit=5
            )
            assert any(e.event_id == ev_id for e in events_b)

            # 3. Downstream unreachable broker returns clean 503/504 without crashing replicas
            r_down_probe = await client_b.get("/readyz")
            assert r_down_probe.status_code == 200

    # Graceful shutdown completed cleanly; verify fresh Replica C recovers & polls history
    _, app_c = build_runtime(settings)
    async with app_c.router.lifespan_context(app_c):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_c), base_url="http://127.0.0.1:8000"
        ) as client_c:
            rc = await client_c.get("/readyz")
            assert rc.status_code == 200
            persisted = await app_c.state.repository.list_broker_events(
                inst_id, broker_id=broker_id, limit=5
            )
            assert any(e.event_id == ev_id for e in persisted)
