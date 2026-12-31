"""Focused unit tests for TTL eviction and reference-counted lock cleanup in idempotency."""

from app.services import idempotency


def test_operation_lock_evicts_idle_lock_on_exit():
    idempotency.reset()
    with idempotency.operation_lock("user-1", "op-1"):
        assert len(idempotency._operation_locks) == 1
    assert len(idempotency._operation_locks) == 0


def test_prune_expired_removes_only_stale_entries():
    idempotency.reset()
    idempotency.record_result("user-1", "op-old", {"status": "ok"})
    now = idempotency._now_ms()
    idempotency._applied[("user-1", "op-old")] = (now - idempotency.DEFAULT_TTL_MS - 10, {"status": "ok"})
    idempotency.record_result("user-1", "op-new", {"status": "ok"})

    removed = idempotency.prune_expired(now_ms=now)
    assert removed == 1
    assert idempotency.get_result("user-1", "op-old") is None
    assert idempotency.get_result("user-1", "op-new") == {"status": "ok"}
