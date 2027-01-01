from datetime import datetime, timedelta

from app.routers import alerts


def test_prune_suppression_cache_evicts_expired_entries():
    alerts.suppression_cache.clear()
    now = datetime(2026, 1, 1, 12, 0, 0)
    alerts.suppression_cache["expired-1"] = now - timedelta(seconds=10)
    alerts.suppression_cache["active-1"] = now + timedelta(seconds=60)

    alerts._prune_suppression_cache(now)

    assert "expired-1" not in alerts.suppression_cache
    assert "active-1" in alerts.suppression_cache
    alerts.suppression_cache.clear()


def test_prune_suppression_cache_bounds_size(monkeypatch):
    alerts.suppression_cache.clear()
    monkeypatch.setattr(alerts, "MAX_SUPPRESSION_CACHE_SIZE", 3)
    now = datetime(2026, 1, 1, 12, 0, 0)
    for idx in range(4):
        alerts.suppression_cache[f"k-{idx}"] = now + timedelta(seconds=60)

    alerts._prune_suppression_cache(now)

    assert len(alerts.suppression_cache) == 2
    assert "k-0" not in alerts.suppression_cache
    assert "k-1" not in alerts.suppression_cache
    assert "k-2" in alerts.suppression_cache
    assert "k-3" in alerts.suppression_cache
    alerts.suppression_cache.clear()
