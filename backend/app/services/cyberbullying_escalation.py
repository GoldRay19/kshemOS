"""Escalation-velocity tracking and guardian notification trigger for cyberbullying events.

Prevents notification storms via cooldown suppression and avoids triggering guardian
alerts on isolated incidents or low-severity disagreements. Never embeds raw abusive
message text in guardian alert payloads.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any


def _parse_iso(raw: Any, fallback: datetime) -> datetime:
    if isinstance(raw, datetime):
        return raw.astimezone(timezone.utc) if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
    if isinstance(raw, str) and raw.strip():
        try:
            dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
            return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return fallback
    return fallback


def evaluate_escalation_velocity(
    events: list[dict[str, Any]],
    *,
    window_minutes: float = 60.0,
    escalation_slope_threshold: float = 0.12,
    peak_severity_threshold: float = 0.65,
    cooldown_minutes: float = 30.0,
    last_notified_at: str | None = None,
    reference_time: datetime | None = None,
) -> dict[str, Any]:
    """Evaluate sliding-window severity slope and decide whether to trigger a guardian alert."""
    if window_minutes <= 0:
        raise ValueError("window_minutes must be positive.")
    if cooldown_minutes < 0:
        raise ValueError("cooldown_minutes cannot be negative.")

    ref_dt = reference_time or datetime.now(timezone.utc)
    if ref_dt.tzinfo is None:
        ref_dt = ref_dt.replace(tzinfo=timezone.utc)
    window_start = ref_dt - timedelta(minutes=window_minutes)

    seen_ids: set[str] = set()
    in_window: list[tuple[datetime, float]] = []
    duplicates_ignored = 0

    for item in events or []:
        if not isinstance(item, dict):
            continue
        eid = str(item.get("event_id") or "").strip()
        if eid:
            if eid in seen_ids:
                duplicates_ignored += 1
                continue
            seen_ids.add(eid)
        try:
            sev = max(0.0, min(1.0, float(item.get("severity", 0.0))))
        except (TypeError, ValueError):
            continue
        ts = _parse_iso(item.get("timestamp"), ref_dt)
        if window_start <= ts <= ref_dt:
            in_window.append((ts, sev))

    in_window.sort(key=lambda pair: pair[0])
    count = len(in_window)
    peak_severity = round(max((s for _, s in in_window), default=0.0), 4)
    if count >= 2:
        slope = round((in_window[-1][1] - in_window[0][1]) / (count - 1), 4)
    else:
        slope = 0.0

    severe_count = sum(1 for _, s in in_window if s >= 0.85)
    sustained_escalation = (
        (count >= 3 and slope >= escalation_slope_threshold and peak_severity >= peak_severity_threshold)
        or severe_count >= 2
    )

    suppressed_by_cooldown = False
    if sustained_escalation and last_notified_at:
        last_dt = _parse_iso(last_notified_at, datetime.min.replace(tzinfo=timezone.utc))
        if (ref_dt - last_dt).total_seconds() < cooldown_minutes * 60.0:
            suppressed_by_cooldown = True

    trigger_guardian_alert = sustained_escalation and not suppressed_by_cooldown

    return {
        "events_in_window": count,
        "duplicates_ignored": duplicates_ignored,
        "window_minutes": window_minutes,
        "severity_slope": slope,
        "peak_severity": peak_severity,
        "severe_event_count": severe_count,
        "escalation_detected": sustained_escalation,
        "notification_suppressed_by_cooldown": suppressed_by_cooldown,
        "trigger_guardian_alert": trigger_guardian_alert,
        "guardian_summary": (
            f"Repeated escalating harassment pattern detected ({count} events, peak severity {peak_severity:.2f})."
            if trigger_guardian_alert
            else None
        ),
    }
