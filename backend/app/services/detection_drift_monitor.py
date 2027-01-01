"""Rolling precision/recall drift monitoring and advisory threshold recalibration alerts.

Never mutates production thresholds automatically and refuses to emit recalibration
recommendations when sample size is below `min_samples`.
"""

from __future__ import annotations

from typing import Any


def _safe_rate(num: float, den: float) -> float:
    return round(num / den, 4) if den > 0 else 0.0


def evaluate_detection_drift(
    *,
    baseline_precision: float,
    baseline_recall: float,
    current_threshold: float,
    tp: int,
    fp: int,
    fn: int,
    tn: int,
    max_precision_drop: float = 0.08,
    max_recall_drop: float = 0.08,
    min_samples: int = 20,
) -> dict[str, Any]:
    """Compare rolling confusion-matrix metrics against baseline SLAs and emit drift alerts."""
    if not (0.0 <= baseline_precision <= 1.0 and 0.0 <= baseline_recall <= 1.0):
        raise ValueError("Baseline precision and recall must be in [0.0, 1.0].")
    if not (0.0 <= current_threshold <= 1.0):
        raise ValueError("current_threshold must be in [0.0, 1.0].")
    if min(tp, fp, fn, tn) < 0:
        raise ValueError("Confusion matrix counts cannot be negative.")
    if min_samples < 1:
        raise ValueError("min_samples must be at least 1.")

    total = tp + fp + fn + tn
    precision = _safe_rate(tp, tp + fp)
    recall = _safe_rate(tp, tp + fn)
    fpr = _safe_rate(fp, fp + tn)
    fnr = _safe_rate(fn, fn + tp)

    if total < min_samples:
        return {
            "status": "insufficient_data",
            "drift_detected": False,
            "auto_applied": False,
            "sample_count": total,
            "min_samples": min_samples,
            "metrics": {"precision": precision, "recall": recall, "fpr": fpr, "fnr": fnr},
            "alerts": [],
            "recommended_threshold": current_threshold,
            "recommendation": "Collect additional labeled samples before evaluating drift.",
        }

    precision_delta = round(precision - baseline_precision, 4)
    recall_delta = round(recall - baseline_recall, 4)
    precision_breach = precision_delta < -abs(max_precision_drop)
    recall_breach = recall_delta < -abs(max_recall_drop)

    alerts: list[dict[str, Any]] = []
    if precision_breach:
        alerts.append(
            {
                "type": "precision_drop",
                "severity": "high" if abs(precision_delta) >= 0.15 else "medium",
                "baseline": baseline_precision,
                "current": precision,
                "delta": precision_delta,
                "detail": "False-positive rate elevated relative to baseline precision SLA.",
            }
        )
    if recall_breach:
        alerts.append(
            {
                "type": "recall_drop",
                "severity": "high" if abs(recall_delta) >= 0.15 else "medium",
                "baseline": baseline_recall,
                "current": recall,
                "delta": recall_delta,
                "detail": "False-negative rate elevated relative to baseline recall SLA.",
            }
        )

    if precision_breach and recall_breach:
        recommended_threshold = current_threshold
        recommendation = (
            "Both precision and recall degraded; threshold tuning alone is insufficient. "
            "Investigate data quality and schedule model/rule retraining."
        )
    elif precision_breach:
        recommended_threshold = round(min(0.95, current_threshold + 0.05), 4)
        recommendation = f"Review raising detection threshold from {current_threshold} to {recommended_threshold}."
    elif recall_breach:
        recommended_threshold = round(max(0.10, current_threshold - 0.05), 4)
        recommendation = f"Review lowering detection threshold from {current_threshold} to {recommended_threshold}."
    else:
        recommended_threshold = current_threshold
        recommendation = "Metrics remain within baseline SLA bounds."

    return {
        "status": "drift_detected" if alerts else "healthy",
        "drift_detected": bool(alerts),
        "auto_applied": False,
        "sample_count": total,
        "min_samples": min_samples,
        "metrics": {
            "precision": precision,
            "recall": recall,
            "fpr": fpr,
            "fnr": fnr,
            "precision_delta": precision_delta,
            "recall_delta": recall_delta,
        },
        "alerts": alerts,
        "current_threshold": current_threshold,
        "recommended_threshold": recommended_threshold,
        "recommendation": recommendation,
    }
