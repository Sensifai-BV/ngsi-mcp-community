"""Broker push-notification webhooks (NGSI-LD / NGSI-v2 subscriptions) with shared-secret auth."""

from __future__ import annotations

import hmac
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from mcp.server.subscriptions import ResourceUpdated, SubscriptionBus

from contextbridge.adapters.outbound.secrets import resolve_secret_string
from contextbridge.domain import (
    DEFAULT_MAX_RESPONSE_BYTES,
    BrokerNotificationEvent,
    EventEnvelope,
)
from contextbridge.infrastructure.telemetry import METRICS
from contextbridge.ports import EventBusPort, RepositoryPort


def create_webhook_router(
    *,
    repository: RepositoryPort,
    broker_webhook_secret: str | None = None,
    default_installation_id: str = "default",
    subscription_bus: SubscriptionBus | None = None,
    event_bus: EventBusPort | None = None,
    on_broker_event: Any | None = None,
) -> APIRouter:
    router = APIRouter()

    async def _process_broker_notification(
        request: Request, *, installation_id: str, broker_id: str
    ) -> JSONResponse:
        broker = await repository.get_broker(installation_id, broker_id)
        if broker is None:
            return JSONResponse(
                status_code=404,
                content={"error": {"code": "BROKER_NOT_FOUND", "message": "Unknown broker."}},
            )
        inst = await repository.get_installation(broker.installation_id)
        if inst is not None and not inst.permissions.allow_webhook_push:
            return JSONResponse(
                status_code=403,
                content={
                    "error": {
                        "code": "FORBIDDEN",
                        "message": "Broker push webhooks are disabled in panel permissions.",
                    }
                },
            )

        # A per-broker secret ref takes precedence; BROKER_WEBHOOK_SECRET is the shared fallback.
        expected_secret = resolve_secret_string(broker.webhook_secret_ref) or broker_webhook_secret
        if not expected_secret:
            return JSONResponse(
                status_code=503,
                content={
                    "error": {
                        "code": "WEBHOOK_NOT_CONFIGURED",
                        "message": "Broker webhook secret not configured.",
                    }
                },
            )

        presented = request.headers.get("x-contextbridge-webhook-secret", "").strip()
        if not presented:
            auth_hdr = request.headers.get("authorization", "")
            if auth_hdr.lower().startswith("bearer "):
                presented = auth_hdr[7:].strip()
        if not presented or not hmac.compare_digest(presented, expected_secret):
            METRICS.record_auth_check(surface="webhook", outcome="deny")
            return JSONResponse(
                status_code=401,
                content={
                    "error": {
                        "code": "UNAUTHENTICATED",
                        "message": "Invalid broker webhook secret.",
                    }
                },
            )
        METRICS.record_auth_check(surface="webhook", outcome="allow")

        raw_body = await request.body()
        if len(raw_body) > DEFAULT_MAX_RESPONSE_BYTES:
            return JSONResponse(
                status_code=413,
                content={
                    "error": {
                        "code": "RESPONSE_TOO_LARGE",
                        "message": "Notification payload exceeds byte budget.",
                    }
                },
            )

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return JSONResponse(
                status_code=400,
                content={"error": {"code": "VALIDATION_FAILED", "message": "Invalid JSON body."}},
            )
        if not isinstance(payload, dict):
            return JSONResponse(
                status_code=400,
                content={
                    "error": {
                        "code": "VALIDATION_FAILED",
                        "message": "Notification body must be a JSON object.",
                    }
                },
            )

        req_tenant = (
            request.headers.get("ngsild-tenant") or request.headers.get("fiware-service") or ""
        ).strip() or None
        if req_tenant and broker.allowed_tenants and req_tenant not in broker.allowed_tenants:
            return JSONResponse(
                status_code=403,
                content={
                    "error": {
                        "code": "TENANT_ACCESS_DENIED",
                        "message": "Notification tenant is not allowed for this broker.",
                    }
                },
            )

        now = datetime.now(UTC)
        notified_at = now
        raw_notified = payload.get("notifiedAt")
        if isinstance(raw_notified, str) and raw_notified.strip():
            try:
                parsed_dt = datetime.fromisoformat(raw_notified.strip())
                notified_at = parsed_dt if parsed_dt.tzinfo else parsed_dt.replace(tzinfo=UTC)
            except ValueError:
                pass

        data_items = payload.get("data")
        entity_ids: list[str] = []
        entity_types: list[str] = []
        if isinstance(data_items, list):
            for entry in data_items:
                if isinstance(entry, dict):
                    if isinstance(entry.get("id"), str):
                        entity_ids.append(entry["id"])
                    if isinstance(entry.get("type"), str):
                        entity_types.append(entry["type"])

        sub_id_raw = payload.get("subscriptionId")
        sub_id = str(sub_id_raw) if sub_id_raw else None
        event_id = str(payload.get("id") or f"bev_{uuid.uuid4().hex}")[:128]
        event = BrokerNotificationEvent(
            event_id=event_id,
            installation_id=broker.installation_id,
            broker_id=broker.broker_id,
            tenant=req_tenant,
            subscription_id=sub_id,
            notified_at=notified_at,
            entity_ids=tuple(entity_ids),
            entity_types=tuple(dict.fromkeys(entity_types)),
            payload=payload,
            received_at=now,
        )
        await repository.append_broker_event(event)

        if event_bus is not None:
            await event_bus.publish(
                EventEnvelope(
                    event_id=f"eb_{event_id}",
                    installation_id=broker.installation_id,
                    topic=f"broker.notifications.{broker.broker_id}",
                    tenant=req_tenant,
                    partition_key=broker.broker_id,
                    payload={
                        "broker_event_id": event_id,
                        "broker_id": broker.broker_id,
                        "subscription_id": sub_id,
                        "entity_ids": entity_ids,
                        "entity_types": list(dict.fromkeys(entity_types)),
                    },
                    created_at=now,
                )
            )

        if subscription_bus is not None:
            await subscription_bus.publish(ResourceUpdated(uri="events://brokers/all"))
            await subscription_bus.publish(
                ResourceUpdated(uri=f"events://brokers/{broker.broker_id}")
            )
        if on_broker_event is not None:
            on_broker_event(broker.installation_id, broker.broker_id, req_tenant)

        return JSONResponse(
            status_code=200,
            content={
                "received": True,
                "event_id": event_id,
                "broker_id": broker.broker_id,
                "entity_count": len(entity_ids),
            },
        )

    @router.post("/webhooks/brokers/{broker_id}")
    async def handle_broker_notification(request: Request, broker_id: str) -> JSONResponse:
        return await _process_broker_notification(
            request, installation_id=default_installation_id, broker_id=broker_id
        )

    @router.post("/webhooks/installations/{installation_id}/brokers/{broker_id}")
    async def handle_installation_broker_notification(
        request: Request, installation_id: str, broker_id: str
    ) -> JSONResponse:
        return await _process_broker_notification(
            request, installation_id=installation_id, broker_id=broker_id
        )

    return router
