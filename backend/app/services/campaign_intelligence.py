"""Campaign intelligence aggregation, correlation, and forecast storage."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from threading import Lock
from typing import Any

from app.services.campaign_evolution import group_campaign_variants
from app.services.emerging_threat_detector import detect_emerging_threats
from app.services.threat_forecasting import generate_threat_forecast

_LOCK = Lock()
_INCIDENTS: list[dict[str, Any]] = []
_FORECASTS: dict[str, dict[str, Any]] = {}


def reset_intelligence_store() -> None:
    with _LOCK:
        _INCIDENTS.clear()
        _FORECASTS.clear()


def add_intelligence_incidents(items: list[dict[str, Any]]) -> int:
    with _LOCK:
        _INCIDENTS.extend(deepcopy(items))
        return len(_INCIDENTS)


def _filter_incidents(
    *,
    region: str = "",
    language: str = "",
    category: str = "",
) -> list[dict[str, Any]]:
    with _LOCK:
        items = deepcopy(_INCIDENTS)
    if region:
        items = [i for i in items if str(i.get("region") or "").lower() == region.lower()]
    if language:
        items = [i for i in items if str(i.get("language") or "").lower() == language.lower()]
    if category:
        items = [i for i in items if str(i.get("category") or "").lower() == category.lower()]
    return items


def get_campaigns(*, region: str = "", language: str = "", category: str = "") -> list[dict[str, Any]]:
    filtered = _filter_incidents(region=region, language=language, category=category)
    return group_campaign_variants(filtered)


def get_campaign_by_id(campaign_id: str) -> dict[str, Any] | None:
    for camp in get_campaigns():
        if camp["campaign_id"] == campaign_id:
            return camp
    return None


def get_emerging_threats(
    *,
    growth_ratio_threshold: float = 1.5,
    min_recent_count: int = 2,
) -> list[dict[str, Any]]:
    with _LOCK:
        items = sorted(deepcopy(_INCIDENTS), key=lambda x: str(x.get("timestamp") or ""))
    if len(items) < 2:
        return []
    mid = max(1, len(items) // 2)
    return detect_emerging_threats(
        items[mid:],
        items[:mid],
        growth_ratio_threshold=growth_ratio_threshold,
        min_recent_count=min_recent_count,
    )


def get_trends(*, region: str = "", language: str = "", category: str = "") -> list[dict[str, Any]]:
    filtered = _filter_incidents(region=region, language=language, category=category)
    day_counts = Counter(str(i.get("timestamp") or "")[:10] for i in filtered if i.get("timestamp"))
    return [{"date": day, "count": count} for day, count in sorted(day_counts.items())]


def create_and_store_forecast(
    *,
    forecast_horizon_days: int = 7,
    region: str = "",
    language: str = "",
    category: str = "",
) -> dict[str, Any]:
    trends = get_trends(region=region, language=language, category=category)
    fc = generate_threat_forecast(
        trends,
        forecast_horizon_days=forecast_horizon_days,
        category=category or "all",
        region=region or "all",
        language=language or "all",
    )
    with _LOCK:
        _FORECASTS[fc["forecast_id"]] = deepcopy(fc)
    return fc


def get_forecast_by_id(forecast_id: str) -> dict[str, Any] | None:
    with _LOCK:
        fc = _FORECASTS.get(forecast_id)
        return deepcopy(fc) if fc else None
