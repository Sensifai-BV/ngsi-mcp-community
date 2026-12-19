"""Pure domain model and canonical payload hashing for single-use write approvals."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any


class ApprovalStatus(StrEnum):
    """Lifecycle states of a human write-approval transaction."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    CONSUMED = "consumed"
    EXPIRED = "expired"


def compute_write_payload_hash(
    *,
    operation_type: str,
    broker_id: str,
    tenant: str | None,
    target_id: str,
    payload: dict[str, Any],
    context_urls: tuple[str, ...] = (),
) -> str:
    """Compute canonical SHA-256 hex digest binding approval to exact write arguments."""
    canonical_obj = {
        "operation_type": operation_type,
        "broker_id": broker_id,
        "tenant": tenant,
        "target_id": target_id,
        "context_urls": list(context_urls),
        "payload": payload,
    }
    encoded = json.dumps(
        canonical_obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class WriteApprovalRequest:
    """Single-use, payload-hashed, expiring human approval transaction."""

    approval_id: str
    installation_id: str
    requester_subject: str
    broker_id: str
    tenant: str | None
    operation_type: str
    target_id: str
    payload_sha256: str
    summary: str
    status: ApprovalStatus
    expires_at: datetime
    created_at: datetime
    approver_subject: str | None = None
    approved_at: datetime | None = None
    consumed_at: datetime | None = None
    decision_note: str | None = None
