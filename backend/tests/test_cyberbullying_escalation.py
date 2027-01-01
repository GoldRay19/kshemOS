import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.cyberbullying_escalation import evaluate_escalation_velocity  # noqa: E402


def test_sustained_escalation_triggers_guardian_alert_with_cooldown():
    now = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
    events = [
        {"event_id": "e1", "timestamp": (now - timedelta(minutes=30)).isoformat(), "severity": 0.30},
        {"event_id": "e2", "timestamp": (now - timedelta(minutes=15)).isoformat(), "severity": 0.60},
        {"event_id": "e3", "timestamp": (now - timedelta(minutes=2)).isoformat(), "severity": 0.85},
        {"event_id": "e3", "timestamp": (now - timedelta(minutes=2)).isoformat(), "severity": 0.85},
    ]

    triggered = evaluate_escalation_velocity(events, reference_time=now)
    assert triggered["escalation_detected"] is True
    assert triggered["trigger_guardian_alert"] is True
    assert triggered["duplicates_ignored"] == 1
    assert triggered["severity_slope"] > 0.2

    suppressed = evaluate_escalation_velocity(
        events,
        last_notified_at=(now - timedelta(minutes=10)).isoformat(),
        cooldown_minutes=30.0,
        reference_time=now,
    )
    assert suppressed["escalation_detected"] is True
    assert suppressed["notification_suppressed_by_cooldown"] is True
    assert suppressed["trigger_guardian_alert"] is False


def test_single_incident_does_not_trigger_guardian_alert():
    now = datetime(2027, 1, 1, 12, 0, tzinfo=timezone.utc)
    single = evaluate_escalation_velocity(
        [{"event_id": "s1", "timestamp": now.isoformat(), "severity": 0.45}],
        reference_time=now,
    )
    assert single["escalation_detected"] is False
    assert single["trigger_guardian_alert"] is False
