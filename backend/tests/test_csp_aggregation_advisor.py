import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.routers.csp_reporting import aggregate_csp_violations  # noqa: E402


def test_aggregates_duplicate_csp_reports_and_flags_high_risk():
    reports = [
        {
            "violated_directive": "script-src",
            "blocked_uri": "inline",
            "received_at": "2027-01-01T10:00:00+00:00",
        },
        {
            "violated_directive": "script-src",
            "blocked_uri": "inline",
            "received_at": "2027-01-01T10:05:00+00:00",
        },
        {
            "violated_directive": "script-src",
            "blocked_uri": "eval",
            "received_at": "2027-01-01T10:06:00+00:00",
        },
    ]

    summary = aggregate_csp_violations(reports)
    assert summary["total_reports"] == 3
    assert summary["unique_violations"] == 2
    assert summary["auto_applied"] is False
    assert summary["aggregated"][0]["blocked_uri"] == "inline"
    assert summary["aggregated"][0]["count"] == 2
    risks = {f["risk"] for f in summary["high_risk_flags"]}
    assert risks == {"unsafe-inline", "unsafe-eval"}
