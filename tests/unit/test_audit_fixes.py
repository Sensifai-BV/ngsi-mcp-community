"""Regression tests for Phase 2 engineering audit findings (AUDIT-03 .. AUDIT-08)."""

from __future__ import annotations

import httpx
import pytest

from contextbridge.adapters.outbound.ngsi_ld import OrionLdAdapter
from contextbridge.adapters.outbound.postgres import InMemoryRepository
from contextbridge.adapters.outbound.secrets import EnvSecretStoreAdapter, validate_secret_ref
from contextbridge.adapters.outbound.smart_data_models import OfflineSmartDataModelsAdapter
from contextbridge.application import ContextBridgeService
from contextbridge.domain import (
    BrokerAuthMode,
    BrokerProfile,
    BrokerVendor,
    DomainError,
    ErrorCode,
    Principal,
)
from contextbridge.infrastructure.config import Settings
from contextbridge.infrastructure.logging import StructlogAuditAdapter
from contextbridge.infrastructure.telemetry import configure_telemetry


def test_settings_accepts_compose_aliases_and_json_or_csv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALLOWED_HOSTS", '["mcp.customer.eu","localhost:8000"]')
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://mcp.customer.eu, https://admin.customer.eu")
    monkeypatch.setenv("DB_POOL_SIZE", "12")
    monkeypatch.setenv("MCP_AUTH_MODE", "stdio_local")
    monkeypatch.setenv("APP_ENV", "development")

    settings = Settings()
    assert settings.OTEL_SERVICE_NAME == "sensifai-ngsi-mcp"
    assert settings.allowed_hosts_list() == ["mcp.customer.eu", "localhost:8000"]
    assert settings.allowed_origins_list() == [
        "https://mcp.customer.eu",
        "https://admin.customer.eu",
    ]
    assert settings.DATABASE_POOL_SIZE == 12


def test_validate_secret_ref_enforces_schemes_and_rejects_raw_tokens() -> None:
    assert validate_secret_ref(None, BrokerAuthMode.NONE) is None
    assert (
        validate_secret_ref("bearer-env://BROKER_EU_TOKEN", BrokerAuthMode.STATIC_HEADER)
        == "bearer-env://BROKER_EU_TOKEN"
    )
    assert (
        validate_secret_ref("env://BROKER_EU_HEADERS", BrokerAuthMode.STATIC_HEADER)
        == "env://BROKER_EU_HEADERS"
    )

    for bad_ref, mode in [
        ("Bearer raw-jwt-must-be-rejected", BrokerAuthMode.STATIC_HEADER),
        ("raw-password", BrokerAuthMode.STATIC_HEADER),
        ("bearer-env://lowercase_bad", BrokerAuthMode.STATIC_HEADER),
        (None, BrokerAuthMode.STATIC_HEADER),
        ("bearer-env://SHOULD_BE_EMPTY", BrokerAuthMode.NONE),
    ]:
        with pytest.raises(DomainError) as exc:
            validate_secret_ref(bad_ref, mode)
        assert exc.value.code == ErrorCode.VALIDATION_FAILED


def test_configure_telemetry_is_idempotent() -> None:
    configure_telemetry(service_name="sensifai-ngsi-mcp")
    configure_telemetry(service_name="sensifai-ngsi-mcp")


async def test_failed_broker_probe_persists_last_probe_ok_false() -> None:
    def failing_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timeout")

    repo = InMemoryRepository()
    broker = BrokerProfile(
        broker_id="b-down",
        installation_id="inst-1",
        display_name="Down Broker",
        vendor=BrokerVendor.ORION_LD,
        base_url="https://down.customer.eu",
        allowed_tenants=(),
        allowed_context_urls=(),
        auth_mode=BrokerAuthMode.NONE,
    )
    await repo.upsert_broker(broker)
    service = ContextBridgeService(
        repository=repo,
        secret_store=EnvSecretStoreAdapter(),
        sdm_port=OfflineSmartDataModelsAdapter(),
        audit=StructlogAuditAdapter(),
        adapters={
            BrokerVendor.ORION_LD: OrionLdAdapter(transport=httpx.MockTransport(failing_handler))
        },
    )
    principal = Principal(
        subject="op",
        issuer="local",
        client_id="cli",
        installation_id="inst-1",
        scopes=frozenset({"ngsi:read"}),
    )
    with pytest.raises(DomainError):
        await service.get_broker_capabilities(principal=principal, broker_id="b-down", refresh=True)

    stored = await repo.get_broker("inst-1", "b-down")
    assert stored is not None
    assert stored.last_probe_ok is False
    assert stored.last_probed_at is not None


async def test_probe_capabilities_preserves_panel_permissions_and_temporal_urls() -> None:
    def ok_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/ngsi-ld/ex/v1/version":
            return httpx.Response(200, json={"orionld version": "1.13.0"})
        return httpx.Response(200, json=[])

    repo = InMemoryRepository()
    broker = BrokerProfile(
        broker_id="b-perms",
        installation_id="inst-1",
        display_name="Perm Broker",
        vendor=BrokerVendor.ORION_LD,
        base_url="https://orion.customer.eu",
        allowed_tenants=("eu-north",),
        allowed_context_urls=(),
        auth_mode=BrokerAuthMode.NONE,
        allow_writes=True,
        allow_deletes=True,
        allow_subscription_writes=True,
        allow_temporal=False,
        temporal_base_url="https://ql.customer.eu",
        webhook_secret_ref="bearer-env://HOOK_SECRET",
    )
    await repo.upsert_broker(broker)
    service = ContextBridgeService(
        repository=repo,
        secret_store=EnvSecretStoreAdapter(),
        sdm_port=OfflineSmartDataModelsAdapter(),
        audit=StructlogAuditAdapter(),
        adapters={BrokerVendor.ORION_LD: OrionLdAdapter(transport=httpx.MockTransport(ok_handler))},
    )
    principal = Principal(
        subject="op",
        issuer="local",
        client_id="cli",
        installation_id="inst-1",
        scopes=frozenset({"ngsi:read"}),
    )
    updated, _ = await service.get_broker_capabilities(
        principal=principal, broker_id="b-perms", refresh=True
    )
    assert updated.last_probe_ok is True
    assert updated.allow_writes is True
    assert updated.allow_deletes is True
    assert updated.allow_subscription_writes is True
    assert updated.allow_temporal is False
    assert updated.temporal_base_url == "https://ql.customer.eu"
    assert updated.webhook_secret_ref == "bearer-env://HOOK_SECRET"
