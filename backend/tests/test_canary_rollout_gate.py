import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.canary_rollout_gate import (  # noqa: E402
    evaluate_canary_sla_gate,
    route_canary_request,
)


def test_deterministic_canary_routing_respects_bounds():
    r1 = route_canary_request(
        request_id="req-42",
        stable_version="v1.0",
        canary_version="v2.0",
        canary_percent=20,
    )
    r2 = route_canary_request(
        request_id="req-42",
        stable_version="v1.0",
        canary_version="v2.0",
        canary_percent=20,
    )
    assert r1 == r2
    assert route_canary_request(
        request_id="req-42", stable_version="v1.0", canary_version="v2.0", canary_percent=0
    )["selected_version"] == "v1.0"
    assert route_canary_request(
        request_id="req-42", stable_version="v1.0", canary_version="v2.0", canary_percent=100
    )["selected_version"] == "v2.0"


def test_canary_sla_breach_triggers_auto_rollback_and_audit():
    audit: list[dict] = []
    breach = evaluate_canary_sla_gate(
        model_id="scam-clf",
        stable_version="v1.0",
        canary_version="v2.0",
        canary_percent=25,
        error_rate=0.07,
        p95_latency_ms=650.0,
        max_error_rate=0.02,
        max_p95_latency_ms=500.0,
        audit_log=audit,
    )
    assert breach["rollback_triggered"] is True
    assert breach["decision"] == "auto_rollback"
    assert breach["active_version"] == "v1.0"
    assert breach["effective_canary_percent"] == 0
    assert len(audit) == 1
    assert audit[0]["action"] == "canary_auto_rollback"

    healthy = evaluate_canary_sla_gate(
        model_id="scam-clf",
        stable_version="v1.0",
        canary_version="v2.0",
        canary_percent=25,
        error_rate=0.005,
        p95_latency_ms=180.0,
    )
    assert healthy["rollback_triggered"] is False
    assert healthy["decision"] == "healthy"
