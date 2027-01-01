import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.live_call_latency_guard import apply_latency_budget_guard  # noqa: E402


def test_sheds_stale_and_overflow_frames_while_keeping_latest():
    now_ms = 10000.0
    frames = [
        {"seq": 1, "timestamp_ms": 7000.0, "text": "very stale"},   # age 3000 > 1500
        {"seq": 2, "timestamp_ms": 9000.0, "text": "older fresh"},  # overflow
        {"seq": 3, "timestamp_ms": 9400.0, "text": "recent 1"},
        {"seq": 3, "timestamp_ms": 9400.0, "text": "dup"},
        {"seq": 4, "timestamp_ms": 9800.0, "text": "latest"},
    ]

    result = apply_latency_budget_guard(
        frames,
        now_ms=now_ms,
        max_queue_depth=2,
        max_frame_age_ms=1500.0,
    )

    assert [f["seq"] for f in result["accepted_frames"]] == [3, 4]
    tel = result["telemetry"]
    assert tel["dropped_stale_count"] == 1
    assert tel["dropped_overflow_count"] == 1
    assert tel["duplicates_ignored"] == 1
    assert tel["backpressure_active"] is True
    assert tel["max_age_ms_observed"] <= 1500.0
