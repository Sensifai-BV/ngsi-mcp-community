"""Composition root & CLI entrypoint for ContextBridge MCP."""

from __future__ import annotations

import argparse
import asyncio
import os
import secrets
import sys
from datetime import UTC, datetime
from typing import Any

import uvicorn
from mcp.server.subscriptions import InMemorySubscriptionBus, ResourceUpdated
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from contextbridge.adapters.inbound.http.api import create_http_router
from contextbridge.adapters.inbound.http.app import create_asgi_app
from contextbridge.adapters.inbound.http.session import DashboardSessionManager
from contextbridge.adapters.inbound.http.webhooks import create_webhook_router
from contextbridge.adapters.inbound.mcp import (
    OAuth2ResourceTokenVerifier,
    create_mcp_server,
)
from contextbridge.adapters.outbound.iot_agent import NodeLibIoTAgentAdapter
from contextbridge.adapters.outbound.logto_oidc import LogtoOidcAdapter
from contextbridge.adapters.outbound.ngsi_ld import (
    OrionLdAdapter,
    OrionV2Adapter,
    ScorpioAdapter,
    StellioAdapter,
)
from contextbridge.adapters.outbound.postgres import (
    InMemoryEventBus,
    InMemoryRepository,
    PostgresDurableEventBus,
    PostgresRepository,
)
from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter
from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
from contextbridge.application import ContextBridgeService
from contextbridge.domain import BrokerVendor, Installation
from contextbridge.infrastructure.config import Settings
from contextbridge.infrastructure.logging import StructlogAuditAdapter, configure_logging
from contextbridge.infrastructure.telemetry import configure_telemetry, force_flush_telemetry
from contextbridge.ports import AuditRecord, BrokerPort, EventBusPort, RepositoryPort


def build_runtime(settings: Settings) -> tuple[Any, Any]:
    """Assemble the hexagonal application graph from validated settings."""
    configure_logging(settings.LOG_LEVEL)
    configure_telemetry(
        service_name=settings.OTEL_SERVICE_NAME,
        otlp_endpoint=settings.OTEL_EXPORTER_OTLP_ENDPOINT,
    )

    sdm_port = OfflineSmartDataModelsAdapter()
    secret_store = EnvSecretStoreAdapter()
    audit_port = StructlogAuditAdapter()
    adapters: dict[BrokerVendor, BrokerPort] = {
        BrokerVendor.ORION_LD: OrionLdAdapter(allow_http_local=settings.ALLOW_LOCAL_HTTP_BROKERS),
        BrokerVendor.STELLIO: StellioAdapter(allow_http_local=settings.ALLOW_LOCAL_HTTP_BROKERS),
        BrokerVendor.SCORPIO: ScorpioAdapter(allow_http_local=settings.ALLOW_LOCAL_HTTP_BROKERS),
        BrokerVendor.ORION_V2: OrionV2Adapter(allow_http_local=settings.ALLOW_LOCAL_HTTP_BROKERS),
    }

    engine: AsyncEngine | None = None
    sf: async_sessionmaker[Any] | None = None
    repository: RepositoryPort
    db_health_check = None

    if settings.DATABASE_URL:
        engine = create_async_engine(
            settings.DATABASE_URL,
            pool_size=settings.DATABASE_POOL_SIZE,
            pool_pre_ping=True,
        )
        sf = async_sessionmaker(engine, expire_on_commit=False)
        pg_repo = PostgresRepository(sf)
        repository = pg_repo

        async def _check_db() -> tuple[bool, str]:
            try:
                async with engine.connect() as conn:
                    await conn.execute(text("SELECT 1"))
                return True, "ok"
            except Exception:
                return False, "database_unreachable"

        db_health_check = _check_db
    else:
        mem_repo = InMemoryRepository()
        mem_repo.installations[settings.DEFAULT_INSTALLATION_ID] = Installation(
            installation_id=settings.DEFAULT_INSTALLATION_ID,
            display_name="Default Installation",
        )
        repository = mem_repo

    oidc_adapter: LogtoOidcAdapter | None = None
    if settings.LOGTO_ENDPOINT and settings.LOGTO_CLIENT_ID and settings.LOGTO_CLIENT_SECRET:
        oidc_adapter = LogtoOidcAdapter(
            endpoint=settings.LOGTO_ENDPOINT,
            client_id=settings.LOGTO_CLIENT_ID,
            client_secret=settings.LOGTO_CLIENT_SECRET,
            scopes=settings.LOGTO_SCOPES,
        )

    service = ContextBridgeService(
        repository=repository,
        secret_store=secret_store,
        sdm_port=sdm_port,
        audit=audit_port,
        adapters=adapters,
        iot_agent_adapter=NodeLibIoTAgentAdapter(
            allow_http_local=settings.ALLOW_LOCAL_HTTP_BROKERS
        ),
    )

    token_verifier = None
    if (
        settings.MCP_AUTH_MODE == "oauth2"
        and settings.MCP_OAUTH_ISSUER
        and settings.MCP_RESOURCE_AUDIENCE
    ):
        jwks_url = (
            settings.MCP_JWKS_URL
            or f"{settings.MCP_OAUTH_ISSUER.rstrip('/')}/.well-known/jwks.json"
        )
        token_verifier = OAuth2ResourceTokenVerifier(
            issuer=settings.MCP_OAUTH_ISSUER,
            resource_audience=settings.MCP_RESOURCE_AUDIENCE,
            jwks_url=jwks_url,
            default_installation_id=settings.DEFAULT_INSTALLATION_ID,
        )

    subscription_bus = InMemorySubscriptionBus()
    event_bus: EventBusPort
    if sf is not None and settings.DATABASE_URL:
        event_bus = PostgresDurableEventBus(
            sf,
            database_url=settings.DATABASE_URL,
            worker_id=f"pid-{os.getpid()}",
        )
    else:
        event_bus = InMemoryEventBus()

    mcp_server = create_mcp_server(
        service=service,
        sdm_port=sdm_port,
        default_installation_id=settings.DEFAULT_INSTALLATION_ID,
        allow_stdio_local=(settings.MCP_AUTH_MODE == "stdio_local"),
        token_verifier=token_verifier,
        issuer_url=settings.MCP_OAUTH_ISSUER,
        resource_server_url=settings.MCP_PUBLIC_URL,
        required_scopes=[s for s in settings.MCP_REQUIRED_SCOPES.split() if s],
        subscription_bus=subscription_bus,
    )

    session_secret = settings.SESSION_SECRET or secrets.token_urlsafe(48)
    session_manager = DashboardSessionManager(
        session_secret=session_secret,
        session_factory=sf,
    )

    http_router = create_http_router(
        service=service,
        repository=repository,
        secret_store=secret_store,
        adapters=adapters,
        session_manager=session_manager,
        oidc_adapter=oidc_adapter,
        public_app_url=settings.PUBLIC_APP_URL,
        mcp_public_url=settings.MCP_PUBLIC_URL,
        allowed_origins=settings.allowed_origins_list(),
        default_installation_id=settings.DEFAULT_INSTALLATION_ID,
        allow_local_http_brokers=settings.ALLOW_LOCAL_HTTP_BROKERS,
        db_health_check=db_health_check,
        event_bus=event_bus,
    )
    webhook_router = create_webhook_router(
        repository=repository,
        broker_webhook_secret=settings.BROKER_WEBHOOK_SECRET,
        default_installation_id=settings.DEFAULT_INSTALLATION_ID,
        subscription_bus=subscription_bus,
        event_bus=event_bus,
        on_broker_event=service.invalidate_broker_cache,
    )

    relay_task: asyncio.Task[None] | None = None

    async def _event_relay_loop() -> None:
        last_seq = await event_bus.latest_sequence()
        while True:
            try:
                await event_bus.wait_for_notification(timeout_seconds=1.5)
                events = await event_bus.poll_broadcast(
                    last_seq, topic_prefix="broker.notifications.", limit=100
                )
                for ev in events:
                    last_seq = max(last_seq, ev.seq_id)
                    broker_id = str(ev.payload.get("broker_id") or "")
                    if broker_id:
                        service.invalidate_broker_cache(ev.installation_id, broker_id, ev.tenant)
                        await subscription_bus.publish(ResourceUpdated(uri="events://brokers/all"))
                        await subscription_bus.publish(
                            ResourceUpdated(uri=f"events://brokers/{broker_id}")
                        )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                await audit_port.emit(
                    AuditRecord(
                        occurred_at=datetime.now(UTC),
                        installation_id=settings.DEFAULT_INSTALLATION_ID,
                        subject="system-event-relay",
                        client_id="event-bus",
                        action="event_relay_poll",
                        broker_id=None,
                        tenant=None,
                        decision="ERROR",
                        error_code=type(exc).__name__,
                        latency_ms=0,
                    )
                )
                await asyncio.sleep(2.0)

    async def _on_startup() -> None:
        nonlocal relay_task
        if isinstance(repository, PostgresRepository):
            await repository.ensure_installation(
                Installation(
                    installation_id=settings.DEFAULT_INSTALLATION_ID,
                    display_name="Default Installation",
                )
            )
        await event_bus.start()
        relay_task = asyncio.create_task(_event_relay_loop())

    async def _on_shutdown() -> None:
        if relay_task is not None:
            relay_task.cancel()
            try:
                await relay_task
            except asyncio.CancelledError:
                pass
        await event_bus.stop()
        force_flush_telemetry()
        if engine is not None:
            await engine.dispose()

    asgi_app = create_asgi_app(
        mcp_server=mcp_server,
        http_router=http_router,
        webhook_router=webhook_router,
        allowed_hosts=settings.allowed_hosts_list(),
        allowed_origins=settings.allowed_origins_list(),
        web_dist_dir=settings.WEB_DIST_DIR,
        extra_lifespan_hooks=(_on_startup, _on_shutdown),
    )
    asgi_app.state.event_bus = event_bus
    asgi_app.state.subscription_bus = subscription_bus
    asgi_app.state.repository = repository
    return mcp_server, asgi_app


def cli(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="contextbridge")
    parser.add_argument(
        "--transport",
        choices=["http", "stdio"],
        default="http",
        help="Transport mode: Streamable HTTP ASGI server (default) or local STDIO.",
    )
    args = parser.parse_args(argv)
    try:
        settings = Settings()
    except Exception as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        sys.exit(2)

    mcp_server, asgi_app = build_runtime(settings)
    if args.transport == "stdio":
        if settings.MCP_AUTH_MODE != "stdio_local":
            print("STDIO mode requires MCP_AUTH_MODE=stdio_local", file=sys.stderr)
            sys.exit(2)
        mcp_server.run(transport="stdio")
    else:
        host = os.environ.get("BIND_HOST", "0.0.0.0")  # noqa: S104
        uvicorn.run(asgi_app, host=host, port=settings.PORT, log_level=settings.LOG_LEVEL.lower())


if __name__ == "__main__":
    cli()
