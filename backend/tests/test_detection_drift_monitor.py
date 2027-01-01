import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.detection_drift_monitor import evaluate_detection_drift  # noqa: E402


def test_precision_and_recall_degradation_emit_drift_alerts():
    fp_spike = evaluate_detection_drift(
        baseline_precision=0.90,
        baseline_recall=0.85,
        current_threshold=0.50,
        tp=30,
        fp=25,
        fn=4,
        tn=41,
    )
    assert fp_spike["drift_detected"] is True
    assert fp_spike["auto_applied"] is False
    assert fp_spike["alerts"][0]["type"] == "precision_drop"
    assert fp_spike["recommended_threshold"] == 0.55

    fn_spike = evaluate_detection_drift(
        baseline_precision=0.90,
        baseline_recall=0.85,
        current_threshold=0.50,
        tp=20,
        fp=1,
        fn=25,
        tn=54,
    )
    assert fn_spike["drift_detected"] is True
    assert fn_spike["alerts"][0]["type"] == "recall_drop"
    assert fn_spike["recommended_threshold"] == 0.45


def test_insufficient_samples_and_healthy_window():
    small = evaluate_detection_drift(
        baseline_precision=0.9,
        baseline_recall=0.9,
        current_threshold=0.5,
        tp=2,
        fp=5,
        fn=2,
        tn=1,
        min_samples=20,
    )
    assert small["status"] == "insufficient_data"
    assert small["drift_detected"] is False
    assert small["recommended_threshold"] == 0.5

    healthy = evaluate_detection_drift(
        baseline_precision=0.88,
        baseline_recall=0.85,
        current_threshold=0.5,
        tp=45,
        fp=5,
        fn=6,
        tn=44,
    )
    assert healthy["status"] == "healthy"
    assert healthy["alerts"] == []
