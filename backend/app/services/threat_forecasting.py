"""Deterministic baseline temporal trend analysis and threat forecasting."""

from __future__ import annotations

from typing import Any
from uuid import uuid4


def generate_threat_forecast(
    daily_counts: list[dict[str, Any]],
    *,
    forecast_horizon_days: int = 7,
    min_observation_points: int = 4,
    category: str = "all",
    region: str = "all",
    language: str = "all",
) -> dict[str, Any]:
    """Generate a reproducible linear-trend baseline forecast; refuses to fabricate when data is insufficient."""
    forecast_id = f"fcst-{uuid4().hex[:10]}"
    n = len(daily_counts)

    if n < min_observation_points:
        return {
            "forecast_id": forecast_id,
            "data_sufficiency": "insufficient_data",
            "observation_window_points": n,
            "min_required_points": min_observation_points,
            "forecast_horizon_days": forecast_horizon_days,
            "category": category,
            "region": region,
            "language": language,
            "confidence": 0.0,
            "predicted_trend": "unknown",
            "historical": daily_counts,
            "predictions": [],
            "explanation": (
                f"Insufficient historical data ({n} points; minimum {min_observation_points} required). "
                "No forecast was fabricated."
            ),
            "disclaimer": "Observed intelligence and probabilistic predictions are strictly separated.",
        }

    ys = [float(pt.get("count", 0)) for pt in daily_counts]
    xs = list(range(n))
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    denom = sum((x - mean_x) ** 2 for x in xs) or 1.0
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / denom
    intercept = mean_y - slope * mean_x

    predictions = [
        {
            "day_offset": h,
            "predicted_count": max(0.0, round(intercept + slope * (n - 1 + h), 2)),
            "is_prediction": True,
        }
        for h in range(1, forecast_horizon_days + 1)
    ]

    if slope > 0.15:
        trend = "increasing"
    elif slope < -0.15:
        trend = "decreasing"
    else:
        trend = "stable"

    confidence = round(min(0.9, 0.35 + 0.05 * min(n, 11)), 2)

    return {
        "forecast_id": forecast_id,
        "data_sufficiency": "sufficient",
        "observation_window_points": n,
        "min_required_points": min_observation_points,
        "forecast_horizon_days": forecast_horizon_days,
        "category": category,
        "region": region,
        "language": language,
        "slope": round(slope, 4),
        "predicted_trend": trend,
        "confidence": confidence,
        "historical": daily_counts,
        "predictions": predictions,
        "explanation": (
            f"Deterministic linear baseline over {n} historical points shows a '{trend}' trend "
            f"(slope={slope:.3f}/period) with confidence {confidence}."
        ),
        "disclaimer": (
            "Forecasts are probabilistic baselines derived from historical counts, "
            "not guaranteed future incident volumes."
        ),
    }
