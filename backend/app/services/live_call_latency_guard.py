"""Latency-budget and drop-frame guard for real-time live call safety streams.

Sheds stale frames exceeding `max_frame_age_ms` and bounds queue depth to
`max_queue_depth` so latest-frame scoring stays responsive under backpressure.
Emits explicit drop-frame telemetry so dropped frames are never confused with silence.
"""

from __future__ import annotations

from typing import Any


def apply_latency_budget_guard(
    frames: list[dict[str, Any]],
    *,
    now_ms: float,
    max_queue_depth: int = 8,
    max_frame_age_ms: float = 1500.0,
) -> dict[str, Any]:
    """Filter stale and overflow frames while preserving sequence/timestamp metadata."""
    if max_queue_depth < 1 or max_queue_depth > 500:
        raise ValueError("max_queue_depth must be between 1 and 500.")
    if max_frame_age_ms <= 0:
        raise ValueError("max_frame_age_ms must be positive.")

    seen_seq: set[int] = set()
    fresh: list[dict[str, Any]] = []
    dropped_stale: list[dict[str, Any]] = []
    duplicates_ignored = 0

    for item in frames or []:
        if not isinstance(item, dict):
            continue
        seq = item.get("seq")
        if seq is not None:
            int_seq = int(seq)
            if int_seq in seen_seq:
                duplicates_ignored += 1
                continue
            seen_seq.add(int_seq)

        try:
            ts_ms = float(item.get("timestamp_ms", now_ms))
        except (TypeError, ValueError):
            continue

        age_ms = max(0.0, now_ms - ts_ms)
        enriched = {
            **item,
            "timestamp_ms": ts_ms,
            "age_ms": round(age_ms, 2),
        }
        if age_ms > max_frame_age_ms:
            dropped_stale.append({"seq": seq, "age_ms": enriched["age_ms"], "reason": "frame_age_ttl_exceeded"})
        else:
            fresh.append(enriched)

    fresh.sort(key=lambda f: (f["timestamp_ms"], int(f["seq"]) if f.get("seq") is not None else 0))

    dropped_overflow: list[dict[str, Any]] = []
    if len(fresh) > max_queue_depth:
        overflow = fresh[:-max_queue_depth]
        fresh = fresh[-max_queue_depth:]
        for f in overflow:
            dropped_overflow.append({"seq": f.get("seq"), "age_ms": f["age_ms"], "reason": "queue_depth_overflow"})

    max_age_observed = max((f["age_ms"] for f in fresh), default=0.0)
    total_dropped = len(dropped_stale) + len(dropped_overflow)

    return {
        "accepted_frames": fresh,
        "telemetry": {
            "accepted_count": len(fresh),
            "dropped_stale_count": len(dropped_stale),
            "dropped_overflow_count": len(dropped_overflow),
            "total_dropped_count": total_dropped,
            "duplicates_ignored": duplicates_ignored,
            "max_age_ms_observed": round(max_age_observed, 2),
            "max_queue_depth": max_queue_depth,
            "max_frame_age_ms": max_frame_age_ms,
            "backpressure_active": total_dropped > 0,
        },
        "dropped_details": dropped_stale + dropped_overflow,
    }
