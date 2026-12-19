"""Unit tests verifying structured audit/log redaction and stderr isolation."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from contextbridge.infrastructure.logging import StructlogAuditAdapter, _redact_processor
from contextbridge.ports import AuditRecord


def test_redact_processor_masks_nested_secrets() -> None:
    event = {
        "event": "broker_probe",
        "authorization": "Bearer secret-jwt-token",
        "api_key": "smp_live_12345",
        "nested": {
            "client_secret": "logto-secret",
            "password": "db-password",
            "safe_field": "orion-ld",
        },
        "list_items": [{"webhook_secret": "whsec_abc", "id": "b1"}],
    }
    redacted = _redact_processor(None, "info", event)
    serialized = json.dumps(redacted)
    assert "secret-jwt-token" not in serialized
    assert "smp_live_12345" not in serialized
    assert "logto-secret" not in serialized
    assert "db-password" not in serialized
    assert "whsec_abc" not in serialized
    assert redacted["nested"]["safe_field"] == "orion-ld"


async def test_audit_adapter_emits_redacted_records_without_secret_leaks(capsys: object) -> None:
    audit = StructlogAuditAdapter()
    await audit.emit(
        AuditRecord(
            occurred_at=datetime(2026, 11, 30, 10, 0, tzinfo=UTC),
            installation_id="inst-1",
            subject="user-1",
            client_id="mcp-cli",
            action="mcp.tool_call",
            broker_id="b1",
            tenant="eu-de",
            decision="allow",
            error_code=None,
            latency_ms=4.2,
            trace_id="tr-1",
            request_id="req-1",
            metadata={"authorization": "Bearer should-never-appear", "tool": "list_brokers"},
        )
    )
