"""Idempotency ledger for offline incident operations.

Field clients may retry a queued operation after a timeout even though the
server already applied it. Operations carry a client-generated ``operation_id``;
the first application stores its result, and every later attempt returns that
stored result without mutating incident state again.

The ledger is scoped by authenticated subject so one principal can never replay
(or probe) another principal's operation IDs.
"""

from __future__ import annotations

import contextlib
import threading
import time
from typing import Any

from app.services.persistence import (
    SyncOperationRecord,
    get_session,
    persistence_backend,
)

DEFAULT_TTL_MS = 24 * 60 * 60 * 1000

_ledger_lock = threading.Lock()
_applied: dict[tuple[str, str], tuple[int, dict[str, Any]]] = {}

# Serialise attempts for the same operation. FastAPI runs synchronous endpoints
# in a thread pool, so two duplicate retries can otherwise both observe an empty
# ledger and apply the mutation twice.
_operation_locks: dict[tuple[str, str], list[Any]] = {}
_operation_locks_guard = threading.Lock()


def _is_postgres() -> bool:
    return persistence_backend() == "postgres"


def _now_ms() -> int:
    return int(time.time() * 1000)


def prune_expired(now_ms: int | None = None, ttl_ms: int = DEFAULT_TTL_MS) -> int:
    """Remove expired in-memory idempotency results and return the number evicted."""
    cutoff = (_now_ms() if now_ms is None else now_ms) - max(1, int(ttl_ms))
    with _ledger_lock:
        expired_keys = [key for key, (ts, _) in _applied.items() if ts <= cutoff]
        for key in expired_keys:
            del _applied[key]
        return len(expired_keys)


@contextlib.contextmanager
def operation_lock(subject: str | None, operation_id: str | None):
    """Hold an exclusive lock for one subject/operation pair.

    Reference-counts waiters so idle locks are evicted cleanly when released.
    No-op when the client did not supply an operation ID (idempotency off).
    """

    if not operation_id:
        yield
        return

    key = (subject or "anonymous", operation_id)

    with _operation_locks_guard:
        entry = _operation_locks.get(key)
        if entry is None:
            entry = [threading.Lock(), 0]
            _operation_locks[key] = entry
        entry[1] += 1
        lock = entry[0]

    lock.acquire()
    try:
        yield
    finally:
        lock.release()
        with _operation_locks_guard:
            current = _operation_locks.get(key)
            if current is entry:
                current[1] -= 1
                if current[1] <= 0:
                    del _operation_locks[key]


def get_result(
    subject: str | None, operation_id: str | None
) -> dict[str, Any] | None:
    """Return a previously stored result for this subject/operation."""

    if not operation_id:
        return None

    scope = subject or "anonymous"

    if _is_postgres():
        with get_session() as session:
            record = session.get(SyncOperationRecord, (scope, operation_id))
            return dict(record.payload) if record else None

    cutoff = _now_ms() - DEFAULT_TTL_MS
    with _ledger_lock:
        stored = _applied.get((scope, operation_id))
        if stored is None:
            return None
        ts, payload = stored
        if ts <= cutoff:
            del _applied[(scope, operation_id)]
            return None
        return dict(payload)


def record_result(
    subject: str | None,
    operation_id: str | None,
    result: dict[str, Any],
) -> None:
    """Persist the result of an applied operation."""

    if not operation_id:
        return

    scope = subject or "anonymous"
    now = _now_ms()

    if _is_postgres():
        with get_session() as session:
            record = session.get(SyncOperationRecord, (scope, operation_id))
            if record is None:
                session.add(
                    SyncOperationRecord(
                        subject=scope,
                        operation_id=operation_id,
                        payload=result,
                        applied_at=now,
                    )
                )
                session.commit()
        return

    with _ledger_lock:
        _applied[(scope, operation_id)] = (now, dict(result))


def reset() -> None:
    """Clear the in-memory ledger (used by tests and store resets)."""

    with _ledger_lock:
        _applied.clear()

    with _operation_locks_guard:
        _operation_locks.clear()


def compute_request_fingerprint(
    tenant_id: str,
    operation: str,
    payload: dict[str, Any],
) -> str:
    """Generate a stable fingerprint for an idempotent request."""

    import hashlib
    import json

    if not tenant_id or not operation:
        raise ValueError("Tenant ID and operation are required")

    canonical = json.dumps(
        {
            "tenant_id": tenant_id,
            "operation": operation,
            "payload": payload,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )

    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def validate_request_fingerprint(
    stored_fingerprint: str,
    tenant_id: str,
    operation: str,
    payload: dict[str, Any],
) -> bool:
    """Check whether a retry matches the original request."""

    import hmac

    incoming = compute_request_fingerprint(
        tenant_id,
        operation,
        payload,
    )

    if not isinstance(stored_fingerprint, str):
        return False

    return hmac.compare_digest(stored_fingerprint, incoming)
