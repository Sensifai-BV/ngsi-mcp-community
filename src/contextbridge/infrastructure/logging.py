"""Structured JSON logging to stderr with secret and payload redaction."""

from __future__ import annotations

import logging
import sys
from collections.abc import Mapping, MutableMapping
from typing import Any

import structlog

from contextbridge.ports import AuditPort, AuditRecord

SENSITIVE_KEYS = frozenset(
    {
        "authorization",
        "api_key",
        "x-api-key",
        "x-auth-token",
        "cookie",
        "set-cookie",
        "sensifai-signature",
        "client_secret",
        "webhook_secret",
        "secret",
        "access_token",
        "refresh_token",
        "id_token",
        "password",
        "token",
    }
)


def _redact_mapping(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {
            k: ("[REDACTED]" if str(k).lower() in SENSITIVE_KEYS else _redact_mapping(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [_redact_mapping(item) for item in obj]
    return obj


def _redact_processor(
    _logger: Any, _method_name: str, event_dict: MutableMapping[str, Any]
) -> Mapping[str, Any]:
    return {
        k: ("[REDACTED]" if str(k).lower() in SENSITIVE_KEYS else _redact_mapping(v))
        for k, v in event_dict.items()
    }


def configure_logging(level: str = "INFO") -> None:
    """Configure structlog to emit redacted JSON lines strictly to stderr (STDIO-safe)."""
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stderr,
        level=getattr(logging, level.upper(), logging.INFO),
        force=True,
    )
    structlog.configure(
        processors=[
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.add_log_level,
            _redact_processor,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, level.upper(), logging.INFO)
        ),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=True,
    )


class StructlogAuditAdapter(AuditPort):
    """Emits redacted operational audit events via structlog."""

    def __init__(self) -> None:
        self._log = structlog.get_logger("contextbridge.audit")

    async def emit(self, record: AuditRecord) -> None:
        self._log.info(
            "audit.event",
            occurred_at=record.occurred_at.isoformat(),
            installation_id=record.installation_id,
            subject=record.subject,
            client_id=record.client_id,
            action=record.action,
            broker_id=record.broker_id,
            tenant=record.tenant,
            decision=record.decision,
            error_code=record.error_code,
            latency_ms=record.latency_ms,
            trace_id=record.trace_id,
            request_id=record.request_id,
            metadata=record.metadata,
        )
