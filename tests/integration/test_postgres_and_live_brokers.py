"""Integration tests against real PostgreSQL 17 and live Orion-LD 1.13.0, Scorpio 6.0.2,
and Stellio 2.39.1 containers.

Skips gracefully if CONTEXTBRIDGE_RUN_LIVE_INTEGRATION != "1" or target ports are closed.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from contextbridge.adapters.outbound.ngsi_ld import (
    OrionLdAdapter,
    OrionV2Adapter,
    ScorpioAdapter,
    StellioAdapter,
)
from contextbridge.adapters.outbound.postgres import PostgresRepository
from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter
from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
from contextbridge.application import ContextBridgeService
from contextbridge.domain import (
    AggregationMethod,
    BrokerAuthMode,
    BrokerNotificationEvent,
    BrokerProfile,
    BrokerVendor,
    CapabilitySupport,
    DomainError,
    EntityPatchCommand,
    EntityQuery,
    EntityWriteCommand,
    ErrorCode,
    Installation,
    InstallationPermissions,
    Principal,
    ProjectionFormat,
    SubscriptionCreateCommand,
    TemporalEntityQuery,
    TemporalRelation,
)
from contextbridge.infrastructure.logging import StructlogAuditAdapter
from contextbridge.ports import AuditRecord

RUN_LIVE = os.environ.get("CONTEXTBRIDGE_RUN_LIVE_INTEGRATION") == "1"
PG_URL = os.environ.get(
    "CONTEXTBRIDGE_TEST_DATABASE_URL",
    "postgresql+asyncpg://contextbridge:contextbridge_dev_pw@127.0.0.1:15432/contextbridge",
)

pytestmark = pytest.mark.skipif(
    not RUN_LIVE,
    reason="Set CONTEXTBRIDGE_RUN_LIVE_INTEGRATION=1 with test containers running.",
)


async def test_postgres_repository_isolation_webhooks_and_audit() -> None:
    engine = create_async_engine(PG_URL, echo=False)
    try:
        sf: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False)
        async with sf() as s:
            await s.execute(text("SELECT 1"))

        repo = PostgresRepository(sf)
        # Seed two isolated installations via ORM for FK consistency
        from contextbridge.adapters.outbound.postgres.models import InstallationRow

        async with sf() as s:
            for inst_id, name in [("pg-inst-a", "Customer A"), ("pg-inst-b", "Customer B")]:
                if await s.get(InstallationRow, inst_id) is None:
                    s.add(InstallationRow(installation_id=inst_id, display_name=name))
            await s.commit()

        await repo.upsert_broker(
            BrokerProfile(
                broker_id="broker-a",
                installation_id="pg-inst-a",
                display_name="Customer A Orion",
                vendor=BrokerVendor.ORION_LD,
                base_url="http://127.0.0.1:11026",
                allowed_tenants=(),
                allowed_context_urls=(),
                auth_mode=BrokerAuthMode.NONE,
            )
        )
        await repo.upsert_broker(
            BrokerProfile(
                broker_id="broker-b",
                installation_id="pg-inst-b",
                display_name="Customer B Scorpio",
                vendor=BrokerVendor.SCORPIO,
                base_url="http://127.0.0.1:19090",
                allowed_tenants=(),
                allowed_context_urls=(),
                auth_mode=BrokerAuthMode.NONE,
            )
        )

        # Installation scoping check
        a_list = await repo.list_brokers("pg-inst-a")
        assert [b.broker_id for b in a_list] == ["broker-a"]
        assert await repo.get_broker("pg-inst-a", "broker-b") is None

        # Webhook deduplication ON CONFLICT DO NOTHING
        import uuid

        unique_evt = f"evt_pg_dedupe_{uuid.uuid4().hex[:8]}"
        assert await repo.record_webhook_event_if_new(
            event_id=unique_evt,
            event_type="subscription.created",
            payload_hash="deadbeef",
        )
        assert not await repo.record_webhook_event_if_new(
            event_id=unique_evt,
            event_type="subscription.created",
            payload_hash="deadbeef",
        )
        await repo.mark_webhook_status(event_id=unique_evt, status="processed")

        # Audit persistence
        await repo.append_audit(
            AuditRecord(
                occurred_at=datetime.now(UTC),
                installation_id="pg-inst-a",
                subject="pg-user-1",
                client_id="pytest-int",
                action="mcp.list_brokers",
                broker_id="broker-a",
                tenant=None,
                decision="allow",
                error_code=None,
                latency_ms=3.1,
                trace_id="tr-pg",
                request_id="req-pg",
                metadata={"ok": True},
            )
        )
        audits = await repo.list_audit_events("pg-inst-a", limit=5)
        assert len(audits) >= 1

        # Durable dashboard session survives re-instantiation across restarts
        from types import SimpleNamespace

        from contextbridge.adapters.inbound.http.session import DashboardSessionManager

        sm1 = DashboardSessionManager(
            session_secret="durable_pg_secret_key_over_32_bytes", session_factory=sf
        )
        created, signed_cookie = await sm1.create_session(
            issuer="https://auth.sensifai.com/oidc",
            subject="pg-session-user",
            installation_id="pg-inst-a",
        )
        fake_req = SimpleNamespace(cookies={"cb_session": signed_cookie})
        sm2 = DashboardSessionManager(
            session_secret="durable_pg_secret_key_over_32_bytes", session_factory=sf
        )
        restored = await sm2.get_session(fake_req)  # type: ignore[arg-type]
        assert restored is not None
        assert restored.session_id == created.session_id

        # Durable usage_outbox enqueue, error tracking, summary & sent update
        from contextbridge.ports import UsageOutboxRecord

        usage_subject = f"pg-usage-{uuid.uuid4().hex[:8]}"
        usage_id = f"pg_usage_{uuid.uuid4().hex[:12]}"
        await repo.enqueue_usage_event(
            UsageOutboxRecord(
                identifier=usage_id,
                subject_id=usage_subject,
                quantity=2,
                unit="tool_call",
                created_at=datetime.now(UTC),
            )
        )
        # Idempotent duplicate identifier is ignored
        await repo.enqueue_usage_event(
            UsageOutboxRecord(
                identifier=usage_id,
                subject_id=usage_subject,
                quantity=99,
                unit="tool_call",
                created_at=datetime.now(UTC),
            )
        )
        await repo.record_usage_dispatch_error(identifiers=[usage_id], error_code="UPSTREAM_ERROR")
        pending = await repo.list_pending_usage_events(limit=100, subject_id=usage_subject)
        matched = [p for p in pending if p.identifier == usage_id]
        assert len(matched) == 1
        assert matched[0].attempt_count == 1
        assert matched[0].last_error_code == "UPSTREAM_ERROR"
        await repo.mark_usage_events_sent(identifiers=[usage_id], sent_at=datetime.now(UTC))
        usage_sum = await repo.get_usage_summary(subject_id=usage_subject)
        assert usage_sum == {"pending_count": 0, "sent_count": 1, "total_quantity": 2}
        async with sf() as s:
            await s.execute(
                text("DELETE FROM usage_outbox WHERE identifier = :ident"),
                {"ident": usage_id},
            )
            await s.commit()
        assert restored.subject == "pg-session-user"
        await sm2.update_locale(created.session_id, "de")
        restored_de = await sm1.get_session(fake_req)  # type: ignore[arg-type]
        assert restored_de is not None
        assert restored_de.locale == "de"
        await sm2.destroy_session(fake_req)  # type: ignore[arg-type]
        assert await sm1.get_session(fake_req) is None  # type: ignore[arg-type]
    finally:
        await engine.dispose()


@pytest.mark.parametrize(
    ("vendor", "broker_id", "base_url", "expect_scope_q"),
    [
        (BrokerVendor.ORION_LD, "live-orion", "http://127.0.0.1:11026", False),
        (BrokerVendor.SCORPIO, "live-scorpio", "http://127.0.0.1:19090", True),
        (BrokerVendor.STELLIO, "live-stellio", "http://127.0.0.1:18083", True),
    ],
)
async def test_live_brokers_probe_types_attributes_and_queries(
    vendor: BrokerVendor,
    broker_id: str,
    base_url: str,
    expect_scope_q: bool,
) -> None:
    """Verify full end-to-end read path against running Docker NGSI-LD brokers."""
    from contextbridge.adapters.outbound.postgres import InMemoryRepository

    repo = InMemoryRepository()
    adapters = {
        BrokerVendor.ORION_LD: OrionLdAdapter(allow_http_local=True),
        BrokerVendor.SCORPIO: ScorpioAdapter(allow_http_local=True),
        BrokerVendor.STELLIO: StellioAdapter(allow_http_local=True),
    }
    service = ContextBridgeService(
        repository=repo,
        secret_store=EnvSecretStoreAdapter(),
        sdm_port=OfflineSmartDataModelsAdapter(),
        audit=StructlogAuditAdapter(),
        adapters=adapters,  # type: ignore[arg-type]
    )
    principal = Principal(
        subject="integration-operator",
        issuer="local-test",
        client_id="pytest",
        installation_id="inst-live",
        scopes=frozenset({"ngsi:read", "sdm:read", "contextbridge:admin"}),
    )

    profile = BrokerProfile(
        broker_id=broker_id,
        installation_id="inst-live",
        display_name=broker_id,
        vendor=vendor,
        base_url=base_url,
        allowed_tenants=(),
        allowed_context_urls=(),
        auth_mode=BrokerAuthMode.NONE,
    )
    entity_id = "urn:ngsi-ld:WeatherObserved:Integration-Berlin-01"
    payload: dict[str, object] = {
        "id": entity_id,
        "type": "WeatherObserved",
        "location": {
            "type": "GeoProperty",
            "value": {"type": "Point", "coordinates": [13.405, 52.52]},
        },
        "temperature": {
            "type": "Property",
            "value": 14.5,
            "unitCode": "CEL",
            "observedAt": "2026-11-30T09:00:00Z",
        },
    }
    if expect_scope_q:
        payload["scope"] = ["/EU/DE/Berlin"]
        payload["name"] = {
            "type": "LanguageProperty",
            "languageMap": {"en": "Berlin Station", "de": "Messstation Berlin"},
        }

    sub_id = "urn:ngsi-ld:Subscription:Integration-Berlin-01"
    temporal_entity_id = "urn:ngsi-ld:WeatherObserved:Integration-Temporal-01"

    async with httpx.AsyncClient(timeout=10.0) as client:
        await client.delete(f"{base_url}/ngsi-ld/v1/entities/{entity_id}")
        r_seed = await client.post(
            f"{base_url}/ngsi-ld/v1/entities",
            headers={"Content-Type": "application/json"},
            json=payload,
        )
        assert r_seed.status_code in (201, 204), f"Seed failed on {vendor}: {r_seed.text}"
        if vendor in (BrokerVendor.SCORPIO, BrokerVendor.STELLIO):
            await client.delete(f"{base_url}/ngsi-ld/v1/temporal/entities/{temporal_entity_id}")
            r_tseed = await client.post(
                f"{base_url}/ngsi-ld/v1/temporal/entities",
                headers={"Content-Type": "application/json"},
                json={
                    "id": temporal_entity_id,
                    "type": "WeatherObserved",
                    "temperature": [
                        {
                            "type": "Property",
                            "value": 14.5,
                            "unitCode": "CEL",
                            "observedAt": "2026-11-30T09:00:00Z",
                        }
                    ],
                },
            )
            assert r_tseed.status_code in (201, 204), (
                f"Temporal seed failed on {vendor}: {r_tseed.text}"
            )
        if vendor in (BrokerVendor.ORION_LD, BrokerVendor.SCORPIO):
            await client.delete(f"{base_url}/ngsi-ld/v1/subscriptions/{sub_id}")
            r_sub = await client.post(
                f"{base_url}/ngsi-ld/v1/subscriptions",
                headers={"Content-Type": "application/json"},
                json={
                    "id": sub_id,
                    "type": "Subscription",
                    "entities": [{"type": "WeatherObserved"}],
                    "notification": {
                        "endpoint": {
                            "uri": "http://example.invalid/ngsi-webhook",
                            "accept": "application/json",
                            "receiverInfo": [
                                {"key": "Authorization", "value": "Bearer live-secret-123"}
                            ],
                        }
                    },
                },
            )
            assert r_sub.status_code in (201, 204), f"Sub seed failed on {vendor}: {r_sub.text}"

    try:
        # Probe and store updated capability profile
        await repo.upsert_broker(profile)
        updated, caps = await service.get_broker_capabilities(
            principal=principal,
            broker_id=broker_id,
            refresh=True,
        )
        assert updated.last_probe_ok is True
        assert (caps.scope_q == CapabilitySupport.SUPPORTED) is expect_scope_q

        # Verify types, attributes, get_entity, and query_entities
        types = await service.list_entity_types(principal=principal, broker_id=broker_id)
        assert any(t.get("typeName") == "WeatherObserved" for t in types), f"Got types={types}"

        attrs = await service.list_entity_attributes(principal=principal, broker_id=broker_id)
        assert any(a.get("attributeName") == "temperature" for a in attrs), f"Got attrs={attrs}"

        entity = await service.get_entity(
            principal=principal,
            broker_id=broker_id,
            entity_id=entity_id,
            projection=ProjectionFormat.CONCISE.value,
        )
        assert entity["id"] == entity_id

        page = await service.query_entities(
            principal=principal,
            query=EntityQuery(
                broker_id=broker_id,
                entity_type="WeatherObserved",
                projection=ProjectionFormat.KEY_VALUES,
                limit=10,
            ),
        )
        assert page.returned_count >= 1
        assert page.total_count is not None and page.total_count >= 1
        assert any(e.get("id") == entity_id for e in page.entities)

        if not expect_scope_q:
            with pytest.raises(DomainError) as exc_sq:
                await service.query_entities(
                    principal=principal,
                    query=EntityQuery(
                        broker_id=broker_id,
                        entity_type="WeatherObserved",
                        scope_q="/EU/DE/#",
                        limit=10,
                    ),
                )
            assert exc_sq.value.code == ErrorCode.CAPABILITY_UNSUPPORTED
        else:
            page_sq = await service.query_entities(
                principal=principal,
                query=EntityQuery(
                    broker_id=broker_id,
                    entity_type="WeatherObserved",
                    scope_q="/EU/DE/#",
                    limit=10,
                ),
            )
            assert page_sq.returned_count >= 1
            assert any(e.get("id") == entity_id for e in page_sq.entities)

        # P1 Temporal & Subscription API live verification per vendor
        if vendor == BrokerVendor.ORION_LD:
            assert caps.temporal_api == CapabilitySupport.UNSUPPORTED
            assert caps.subscriptions_api == CapabilitySupport.SUPPORTED
            with pytest.raises(DomainError) as exc_tmp:
                await service.query_temporal_entities(
                    principal=principal,
                    query=TemporalEntityQuery(
                        broker_id=broker_id,
                        entity_id=entity_id,
                        timerel=TemporalRelation.AFTER,
                        time_at="2025-01-01T00:00:00Z",
                    ),
                )
            assert exc_tmp.value.code == ErrorCode.CAPABILITY_UNSUPPORTED
            subs = await service.list_subscriptions(principal=principal, broker_id=broker_id)
            assert any(s.get("id") == sub_id for s in subs.entities)
            got_sub = await service.get_subscription(
                principal=principal, broker_id=broker_id, subscription_id=sub_id
            )
            assert got_sub["id"] == sub_id
            receiver = got_sub["notification"]["endpoint"].get("receiverInfo", [])
            if receiver:
                assert receiver[0]["value"] == "[REDACTED]"
        else:
            assert caps.temporal_api == CapabilitySupport.SUPPORTED
            t_page = await service.query_temporal_entities(
                principal=principal,
                query=TemporalEntityQuery(
                    broker_id=broker_id,
                    entity_id=temporal_entity_id,
                    timerel=TemporalRelation.AFTER,
                    time_at="2025-01-01T00:00:00Z",
                    aggr_methods=(AggregationMethod.AVG,),
                    aggr_period_duration="PT1H",
                ),
            )
            assert t_page.returned_count == 1
            assert t_page.entities[0]["id"] == temporal_entity_id
            if vendor == BrokerVendor.SCORPIO:
                assert caps.subscriptions_api == CapabilitySupport.SUPPORTED
                subs = await service.list_subscriptions(principal=principal, broker_id=broker_id)
                assert any(s.get("id") == sub_id for s in subs.entities)
                got_sub = await service.get_subscription(
                    principal=principal, broker_id=broker_id, subscription_id=sub_id
                )
                assert got_sub["id"] == sub_id
                receiver = got_sub["notification"]["endpoint"].get("receiverInfo", [])
                if receiver:
                    assert receiver[0]["value"] == "[REDACTED]"
            elif vendor == BrokerVendor.STELLIO:
                assert caps.subscriptions_api == CapabilitySupport.UNSUPPORTED
                with pytest.raises(DomainError) as exc_sub:
                    await service.list_subscriptions(principal=principal, broker_id=broker_id)
                assert exc_sub.value.code == ErrorCode.CAPABILITY_UNSUPPORTED
    finally:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.delete(f"{base_url}/ngsi-ld/v1/entities/{entity_id}")
            if vendor in (BrokerVendor.SCORPIO, BrokerVendor.STELLIO):
                await client.delete(f"{base_url}/ngsi-ld/v1/temporal/entities/{temporal_entity_id}")
            if vendor in (BrokerVendor.ORION_LD, BrokerVendor.SCORPIO):
                await client.delete(f"{base_url}/ngsi-ld/v1/subscriptions/{sub_id}")


async def test_live_postgres_events_and_governed_broker_writes() -> None:
    import uuid

    engine = create_async_engine(PG_URL, echo=False)
    try:
        sf: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False)
        repo = PostgresRepository(sf)
        await repo.ensure_installation(
            Installation(installation_id="inst-a", display_name="Live Installation A")
        )
        now = datetime.now(UTC)
        ev_id = f"bev_live_{uuid.uuid4().hex[:12]}"
        await repo.update_installation_permissions(
            "inst-a",
            InstallationPermissions(
                allow_entity_writes=True,
                allow_entity_deletes=True,
                require_write_confirmation=False,
            ),
        )
        await repo.upsert_broker(
            BrokerProfile(
                broker_id="live-rw-scorpio",
                installation_id="inst-a",
                display_name="Live RW Scorpio",
                vendor=BrokerVendor.SCORPIO,
                base_url="http://127.0.0.1:19090",
                allowed_tenants=(),
                allowed_context_urls=(),
                allow_writes=True,
                allow_deletes=True,
                temporal_base_url="http://127.0.0.1:19090",
                webhook_secret_ref="bearer-env://LIVE_HOOK_SECRET",
            )
        )
        stored = await repo.get_broker("inst-a", "live-rw-scorpio")
        assert stored is not None
        assert stored.allow_writes is True
        assert stored.allow_deletes is True
        assert stored.temporal_base_url == "http://127.0.0.1:19090"
        assert stored.webhook_secret_ref == "bearer-env://LIVE_HOOK_SECRET"

        await repo.append_broker_event(
            BrokerNotificationEvent(
                event_id=ev_id,
                installation_id="inst-a",
                broker_id="live-rw-scorpio",
                tenant=None,
                subscription_id="urn:ngsi-ld:Subscription:live-1",
                notified_at=now,
                entity_ids=("urn:ngsi-ld:WeatherObserved:LiveWrite1",),
                entity_types=("WeatherObserved",),
                payload={"id": ev_id, "data": []},
                received_at=now,
            )
        )
        events = await repo.list_broker_events("inst-a", broker_id="live-rw-scorpio", limit=10)
        assert any(e.event_id == ev_id for e in events)
        assert await repo.list_broker_events("inst-b", broker_id="live-rw-scorpio", limit=10) == []

        service = ContextBridgeService(
            repository=repo,
            secret_store=EnvSecretStoreAdapter(),
            sdm_port=OfflineSmartDataModelsAdapter(),
            audit=StructlogAuditAdapter(),
            adapters={BrokerVendor.SCORPIO: ScorpioAdapter(allow_http_local=True)},
        )
        principal = Principal(
            subject="live-rw-tester",
            issuer="local",
            client_id="cli",
            installation_id="inst-a",
            scopes=frozenset({"ngsi:read", "ngsi:write"}),
        )
        ent_id = f"urn:ngsi-ld:WeatherObserved:LiveWrite-{uuid.uuid4().hex[:8]}"
        created = await service.upsert_entity(
            principal=principal,
            command=EntityWriteCommand(
                broker_id="live-rw-scorpio",
                entity={
                    "id": ent_id,
                    "type": "WeatherObserved",
                    "temperature": {"type": "Property", "value": 18.2},
                },
                confirm=True,
            ),
        )
        assert created["status"] == "created"

        # Second upsert hits 409 -> seamlessly falls back to PATCH update
        updated = await service.upsert_entity(
            principal=principal,
            command=EntityWriteCommand(
                broker_id="live-rw-scorpio",
                entity={
                    "id": ent_id,
                    "type": "WeatherObserved",
                    "temperature": {"type": "Property", "value": 19.7},
                },
                confirm=True,
            ),
        )
        assert updated["status"] == "updated"

        patched = await service.patch_entity(
            principal=principal,
            command=EntityPatchCommand(
                broker_id="live-rw-scorpio",
                entity_id=ent_id,
                attributes={"temperature": {"type": "Property", "value": 21.1}},
                confirm=True,
            ),
        )
        assert patched["status"] == "patched"

        fetched = await service.get_entity(
            principal=principal,
            broker_id="live-rw-scorpio",
            entity_id=ent_id,
            projection=ProjectionFormat.KEY_VALUES,
        )
        assert fetched["temperature"] == 21.1

        deleted = await service.delete_entity(
            principal=principal,
            broker_id="live-rw-scorpio",
            entity_id=ent_id,
            confirm=True,
        )
        assert deleted["status"] == "deleted"
    finally:
        await engine.dispose()


async def test_live_orion_v2_crud_geo_and_subscriptions() -> None:
    import uuid

    orion_v2_url = os.environ.get("CONTEXTBRIDGE_TEST_ORION_V2_URL", "http://127.0.0.1:11027")
    try:
        async with httpx.AsyncClient(timeout=2.0) as probe_client:
            ver_resp = await probe_client.get(f"{orion_v2_url}/version")
            if ver_resp.status_code >= 400:
                pytest.skip(f"Orion NGSI-v2 not healthy at {orion_v2_url}")
    except httpx.HTTPError:
        pytest.skip(f"Orion NGSI-v2 not running at {orion_v2_url}")

    engine = create_async_engine(PG_URL, echo=False)
    ent_id = f"AirQualityV2-{uuid.uuid4().hex[:8]}"
    sub_id: str | None = None
    try:
        sf: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False)
        repo = PostgresRepository(sf)
        await repo.ensure_installation(
            Installation(installation_id="inst-v2", display_name="Live Orion v2 Installation")
        )
        await repo.update_installation_permissions(
            "inst-v2",
            InstallationPermissions(
                allow_entity_writes=True,
                allow_entity_deletes=True,
                allow_subscription_writes=True,
                require_write_confirmation=False,
            ),
        )
        await repo.upsert_broker(
            BrokerProfile(
                broker_id="live-orion-v2",
                installation_id="inst-v2",
                display_name="Live Orion NGSI-v2",
                vendor=BrokerVendor.ORION_V2,
                base_url=orion_v2_url,
                allowed_tenants=("berlin",),
                allowed_context_urls=(),
                allow_writes=True,
                allow_deletes=True,
                allow_subscription_writes=True,
            )
        )
        service = ContextBridgeService(
            repository=repo,
            secret_store=EnvSecretStoreAdapter(),
            sdm_port=OfflineSmartDataModelsAdapter(),
            audit=StructlogAuditAdapter(),
            adapters={BrokerVendor.ORION_V2: OrionV2Adapter(allow_http_local=True)},
        )
        principal = Principal(
            subject="live-v2-tester",
            issuer="local",
            client_id="cli",
            installation_id="inst-v2",
            scopes=frozenset({"ngsi:read", "ngsi:write"}),
            allowed_tenants=("berlin",),
        )
        updated, caps = await service.get_broker_capabilities(
            principal=principal,
            broker_id="live-orion-v2",
            refresh=True,
        )
        assert updated.last_probe_ok is True
        assert caps.spec_level == "NGSI-v2"
        assert caps.subscriptions_api == CapabilitySupport.SUPPORTED

        await service.upsert_entity(
            principal=principal,
            command=EntityWriteCommand(
                broker_id="live-orion-v2",
                tenant="berlin",
                entity={
                    "id": ent_id,
                    "type": "AirQuality",
                    "@context": "https://example.org/ignored",
                    "pm25": {"type": "Number", "value": 12.4},
                    "location": {
                        "type": "geo:json",
                        "value": {"type": "Point", "coordinates": [13.405, 52.52]},
                    },
                },
                confirm=True,
            ),
        )
        await service.patch_entity(
            principal=principal,
            command=EntityPatchCommand(
                broker_id="live-orion-v2",
                entity_id=ent_id,
                tenant="berlin",
                attributes={"pm25": {"type": "Number", "value": 15.8}},
                confirm=True,
            ),
        )

        page = await service.query_entities(
            principal=principal,
            query=EntityQuery(
                broker_id="live-orion-v2",
                tenant="berlin",
                entity_type="AirQuality",
                georel="near;maxDistance==2000",
                geometry="Point",
                coordinates="[13.405, 52.52]",
                projection=ProjectionFormat.KEY_VALUES,
                include_count=True,
            ),
        )
        assert any(e.get("id") == ent_id and e.get("pm25") == 15.8 for e in page.entities)

        types_res = await service.list_entity_types(
            principal=principal, broker_id="live-orion-v2", tenant="berlin"
        )
        assert any(t.get("typeName") == "AirQuality" for t in types_res)

        created_sub = await service.create_subscription(
            principal=principal,
            command=SubscriptionCreateCommand(
                broker_id="live-orion-v2",
                tenant="berlin",
                subscription={
                    "description": "Live NGSI-v2 subscription test",
                    "subject": {
                        "entities": [{"idPattern": f"^{ent_id}$", "type": "AirQuality"}],
                        "condition": {"attrs": ["pm25"]},
                    },
                    "notification": {
                        "httpCustom": {
                            "url": "http://127.0.0.1:18088/webhooks/brokers/live-orion-v2",
                            "headers": {"Authorization": "Bearer secret-hook-token"},
                        },
                        "attrs": ["pm25"],
                    },
                },
                confirm=True,
            ),
        )
        sub_id = str(created_sub["subscription_id"])
        subs = await service.list_subscriptions(
            principal=principal, broker_id="live-orion-v2", tenant="berlin"
        )
        assert any(s.get("id") == sub_id for s in subs.entities)
        got_sub = await service.get_subscription(
            principal=principal,
            broker_id="live-orion-v2",
            subscription_id=sub_id,
            tenant="berlin",
        )
        assert got_sub["notification"]["httpCustom"]["headers"]["Authorization"] == "[REDACTED]"

        await service.delete_subscription(
            principal=principal,
            broker_id="live-orion-v2",
            subscription_id=sub_id,
            tenant="berlin",
            confirm=True,
        )
        sub_id = None
        await service.delete_entity(
            principal=principal,
            broker_id="live-orion-v2",
            entity_id=ent_id,
            tenant="berlin",
            confirm=True,
        )
    finally:
        async with httpx.AsyncClient(timeout=5.0) as cleanup:
            if sub_id:
                await cleanup.delete(
                    f"{orion_v2_url}/v2/subscriptions/{sub_id}",
                    headers={"Fiware-Service": "berlin"},
                )
            await cleanup.delete(
                f"{orion_v2_url}/v2/entities/{ent_id}",
                headers={"Fiware-Service": "berlin"},
            )
        await engine.dispose()
