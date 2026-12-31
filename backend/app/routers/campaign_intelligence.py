"""API routes for Predictive Scam Campaign Evolution Intelligence & Threat Forecasting."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.security import get_current_principal
from app.services.campaign_intelligence import (
    create_and_store_forecast,
    get_campaign_by_id,
    get_campaigns,
    get_emerging_threats,
    get_forecast_by_id,
    get_trends,
)

router = APIRouter(
    prefix="/api/intelligence",
    tags=["campaign-intelligence"],
    dependencies=[Depends(get_current_principal)],
)


class ForecastRequest(BaseModel):
    forecast_horizon_days: int = Field(default=7, ge=1, le=90)
    region: str = Field(default="", max_length=120)
    language: str = Field(default="", max_length=64)
    category: str = Field(default="", max_length=120)


@router.get("/campaigns")
def list_campaigns(
    region: str = Query(default="", max_length=120),
    language: str = Query(default="", max_length=64),
    category: str = Query(default="", max_length=120),
) -> dict[str, Any]:
    """Retrieve identified scam campaigns filtered by optional region, language, or category."""
    campaigns = get_campaigns(region=region, language=language, category=category)
    return {"campaigns": campaigns, "count": len(campaigns)}


@router.get("/campaigns/{campaign_id}")
def retrieve_campaign(campaign_id: str) -> dict[str, Any]:
    """Retrieve campaign details and evolution history by ID."""
    campaign = get_campaign_by_id(campaign_id)
    if campaign is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Campaign '{campaign_id}' not found.",
        )
    return campaign


@router.get("/emerging-threats")
def list_emerging_threats(
    growth_ratio_threshold: float = Query(default=1.5, ge=1.0, le=100.0),
    min_recent_count: int = Query(default=2, ge=1, le=1000),
) -> dict[str, Any]:
    """Retrieve newly emerging threat patterns and unusual surges."""
    threats = get_emerging_threats(
        growth_ratio_threshold=growth_ratio_threshold,
        min_recent_count=min_recent_count,
    )
    return {"emerging_threats": threats, "count": len(threats)}


@router.post("/forecast", status_code=status.HTTP_201_CREATED)
def generate_forecast(payload: ForecastRequest) -> dict[str, Any]:
    """Generate and store a deterministic threat forecast from available historical trends."""
    return create_and_store_forecast(
        forecast_horizon_days=payload.forecast_horizon_days,
        region=payload.region,
        language=payload.language,
        category=payload.category,
    )


@router.get("/forecast/{forecast_id}")
def retrieve_forecast(forecast_id: str) -> dict[str, Any]:
    """Retrieve a previously generated forecast by ID."""
    forecast = get_forecast_by_id(forecast_id)
    if forecast is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Forecast '{forecast_id}' not found.",
        )
    return forecast


@router.get("/trends")
def retrieve_trends(
    region: str = Query(default="", max_length=120),
    language: str = Query(default="", max_length=64),
    category: str = Query(default="", max_length=120),
) -> dict[str, Any]:
    """Retrieve historical campaign trend counts by date."""
    trends = get_trends(region=region, language=language, category=category)
    return {"trends": trends, "count": len(trends)}
