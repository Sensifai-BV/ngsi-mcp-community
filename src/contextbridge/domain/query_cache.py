"""Tenant- and installation-isolated bounded LRU+TTL query cache with invalidation diagnostics."""

from __future__ import annotations

import hashlib
import json
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any


def compute_query_cache_key(
    *,
    installation_id: str,
    broker_id: str,
    effective_tenant: str | None,
    operation: str,
    params: dict[str, Any],
) -> str:
    """Build a collision-resistant cache key strictly isolated by installation and tenant."""
    canonical = json.dumps(
        {
            "installation_id": installation_id,
            "broker_id": broker_id,
            "tenant": effective_tenant or "__default__",
            "operation": operation,
            "params": params,
        },
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return f"{installation_id}:{broker_id}:{effective_tenant or '_'}:{digest}"


@dataclass(frozen=True)
class _CacheEntry:
    installation_id: str
    broker_id: str
    tenant: str | None
    expires_at: float
    value: Any


class TenantBoundedQueryCache:
    """In-process LRU + TTL read cache scoped by installation, broker, and effective tenant."""

    def __init__(self, *, max_entries: int = 256, ttl_seconds: float = 15.0) -> None:
        self._max_entries = max(1, max_entries)
        self._ttl_seconds = max(0.0, ttl_seconds)
        self._entries: OrderedDict[str, _CacheEntry] = OrderedDict()
        self._hits = 0
        self._misses = 0
        self._evictions = 0
        self._invalidations = 0

    def get(self, key: str, *, now: float | None = None) -> Any | None:
        ts = time.monotonic() if now is None else now
        entry = self._entries.get(key)
        if entry is None:
            self._misses += 1
            return None
        if entry.expires_at <= ts:
            self._entries.pop(key, None)
            self._misses += 1
            return None
        self._entries.move_to_end(key)
        self._hits += 1
        return entry.value

    def set(
        self,
        key: str,
        value: Any,
        *,
        installation_id: str,
        broker_id: str,
        tenant: str | None,
        now: float | None = None,
    ) -> None:
        if self._ttl_seconds <= 0.0:
            return
        ts = time.monotonic() if now is None else now
        self._entries[key] = _CacheEntry(
            installation_id=installation_id,
            broker_id=broker_id,
            tenant=tenant,
            expires_at=ts + self._ttl_seconds,
            value=value,
        )
        self._entries.move_to_end(key)
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)
            self._evictions += 1

    def invalidate_broker(
        self,
        *,
        installation_id: str,
        broker_id: str,
        tenant: str | None = None,
    ) -> int:
        """Invalidate entries matching installation + broker (and optional tenant)."""
        to_delete = [
            k
            for k, entry in self._entries.items()
            if entry.installation_id == installation_id
            and entry.broker_id == broker_id
            and (tenant is None or entry.tenant == tenant)
        ]
        for k in to_delete:
            self._entries.pop(k, None)
        self._invalidations += len(to_delete)
        return len(to_delete)

    def invalidate_installation(self, installation_id: str) -> int:
        to_delete = [
            k for k, entry in self._entries.items() if entry.installation_id == installation_id
        ]
        for k in to_delete:
            self._entries.pop(k, None)
        self._invalidations += len(to_delete)
        return len(to_delete)

    def stats(self, *, installation_id: str | None = None) -> dict[str, int | float]:
        active = (
            sum(1 for e in self._entries.values() if e.installation_id == installation_id)
            if installation_id is not None
            else len(self._entries)
        )
        return {
            "current_entries": active,
            "max_entries": self._max_entries,
            "ttl_seconds": self._ttl_seconds,
            "hits": self._hits,
            "misses": self._misses,
            "evictions": self._evictions,
            "invalidations": self._invalidations,
        }
