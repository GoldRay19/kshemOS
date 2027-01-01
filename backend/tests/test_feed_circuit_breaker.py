import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.feed_circuit_breaker import select_healthy_feed_source  # noqa: E402


def test_stale_primary_trips_circuit_and_fails_over_to_mirror():
    now = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
    sources = [
        {
            "source_id": "primary-certin",
            "is_primary": True,
            "priority": 1,
            "last_updated": (now - timedelta(hours=5)).isoformat(),
            "reachable": True,
        },
        {
            "source_id": "mirror-b",
            "is_primary": False,
            "priority": 3,
            "last_updated": (now - timedelta(minutes=10)).isoformat(),
            "reachable": True,
        },
        {
            "source_id": "mirror-a",
            "is_primary": False,
            "priority": 2,
            "last_updated": (now - timedelta(minutes=20)).isoformat(),
            "reachable": True,
        },
    ]

    result = select_healthy_feed_source(sources, ttl_seconds=3600.0, reference_time=now)
    assert result["status"] == "failover"
    assert result["failover_used"] is True
    assert result["selected_source"] == "mirror-a"
    primary = next(s for s in result["sources"] if s["source_id"] == "primary-certin")
    assert primary["circuit_state"] == "open"
    assert primary["stale"] is True


def test_all_stale_fails_closed():
    now = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
    result = select_healthy_feed_source(
        [{"source_id": "only", "is_primary": True, "last_updated": (now - timedelta(hours=8)).isoformat()}],
        ttl_seconds=3600.0,
        reference_time=now,
    )
    assert result["status"] == "unavailable"
    assert result["selected_source"] is None
    assert result["stale"] is True
