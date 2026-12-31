"""Tests for Predictive Scam Campaign Evolution Intelligence & Forecasting."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers.campaign_intelligence import router as intelligence_router
from app.security import Principal, get_current_principal
from app.services.campaign_evolution import group_campaign_variants, script_similarity
from app.services.campaign_intelligence import (
    add_intelligence_incidents,
    reset_intelligence_store,
)
from app.services.emerging_threat_detector import detect_emerging_threats
from app.services.threat_forecasting import generate_threat_forecast


def _build_test_app(*, authenticated: bool = True) -> FastAPI:
    app = FastAPI()
    app.include_router(intelligence_router)
    if authenticated:
        app.dependency_overrides[get_current_principal] = lambda: Principal(
            subject="analyst-1",
            role="officer",
        )
    return app


def _sample_incidents() -> list[dict]:
    return [
        {
            "incident_id": "inc-1",
            "timestamp": "2026-01-01T10:00:00Z",
            "category": "phishing",
            "region": "Maharashtra",
            "language": "en",
            "channel": "sms",
            "impersonated_org": "SBI",
            "script": "Urgent KYC update required for your SBI account click http://sbi-kyc.example",
            "domains": ["sbi-kyc.example"],
            "payment_ids": ["scam@upi"],
        },
        {
            "incident_id": "inc-2",
            "timestamp": "2026-01-02T11:00:00Z",
            "category": "phishing",
            "region": "Maharashtra",
            "language": "en",
            "channel": "whatsapp",
            "impersonated_org": "SBI",
            "script": "Urgent KYC update required for your SBI account verify http://sbi-kyc.example",
            "domains": ["sbi-kyc.example"],
            "payment_ids": ["scam@upi"],
        },
        {
            "incident_id": "inc-3",
            "timestamp": "2026-01-03T12:00:00Z",
            "category": "investment",
            "region": "Delhi",
            "language": "hi",
            "channel": "telegram",
            "impersonated_org": "ApexTrade",
            "script": "Guaranteed double return crypto VIP group join now",
            "domains": ["apextrade.example"],
            "payment_ids": ["vip@upi"],
        },
        {
            "incident_id": "inc-4",
            "timestamp": "2026-01-04T12:00:00Z",
            "category": "investment",
            "region": "Delhi",
            "language": "hi",
            "channel": "telegram",
            "impersonated_org": "ApexTrade",
            "script": "Guaranteed double return crypto VIP group limited slots",
            "domains": ["apextrade.example"],
            "payment_ids": ["vip@upi"],
        },
    ]


def test_script_similarity_and_campaign_grouping():
    sim_high = script_similarity("urgent kyc update sbi account", "urgent kyc update sbi verify")
    sim_low = script_similarity("urgent kyc update sbi account", "crypto double return vip group")
    assert sim_high > sim_low

    campaigns = group_campaign_variants(_sample_incidents())
    assert len(campaigns) >= 2
    assert any(c["category"] == "phishing" and c["incident_count"] == 2 for c in campaigns)


def test_emerging_threat_detection_finds_new_patterns():
    baseline = [
        {"category": "phishing", "channel": "sms", "timestamp": "2026-01-01T00:00:00Z"},
    ]
    recent = [
        {"category": "investment", "channel": "telegram", "timestamp": "2026-01-05T00:00:00Z"},
        {"category": "investment", "channel": "telegram", "timestamp": "2026-01-06T00:00:00Z"},
    ]
    threats = detect_emerging_threats(recent, baseline, growth_ratio_threshold=1.5, min_recent_count=2)
    assert len(threats) >= 1


def test_forecast_insufficient_data_and_reproducibility():
    insufficient = generate_threat_forecast([{"date": "2026-01-01", "count": 2}])
    assert insufficient["data_sufficiency"] == "insufficient_data"

    trends = [
        {"date": "2026-01-01", "count": 2},
        {"date": "2026-01-02", "count": 4},
        {"date": "2026-01-03", "count": 6},
        {"date": "2026-01-04", "count": 8},
    ]
    fc1 = generate_threat_forecast(trends, forecast_horizon_days=3)
    fc2 = generate_threat_forecast(trends, forecast_horizon_days=3)
    assert fc1["data_sufficiency"] == "sufficient"
    assert len(fc1["predictions"]) == 3
    assert [p["predicted_count"] for p in fc1["predictions"]] == [
        p["predicted_count"] for p in fc2["predictions"]
    ]


def test_intelligence_router_requires_auth():
    client = TestClient(_build_test_app(authenticated=False))
    response = client.get("/api/intelligence/campaigns")
    assert response.status_code in (401, 403)


def test_intelligence_router_endpoints():
    reset_intelligence_store()
    add_intelligence_incidents(_sample_incidents())

    client = TestClient(_build_test_app(authenticated=True))

    res_campaigns = client.get("/api/intelligence/campaigns", params={"region": "Maharashtra"})
    assert res_campaigns.status_code == 200
    data = res_campaigns.json()
    assert data["count"] == 1
    campaign_id = data["campaigns"][0]["campaign_id"]

    res_detail = client.get(f"/api/intelligence/campaigns/{campaign_id}")
    assert res_detail.status_code == 200
    assert res_detail.json()["campaign_id"] == campaign_id

    res_missing = client.get("/api/intelligence/campaigns/does-not-exist")
    assert res_missing.status_code == 404

    res_emerging = client.get("/api/intelligence/emerging-threats")
    assert res_emerging.status_code == 200
    assert "emerging_threats" in res_emerging.json()

    res_trends = client.get("/api/intelligence/trends")
    assert res_trends.status_code == 200
    assert res_trends.json()["count"] == 4

    res_forecast = client.post(
        "/api/intelligence/forecast",
        json={"forecast_horizon_days": 5},
    )
    assert res_forecast.status_code == 201
    forecast_id = res_forecast.json()["forecast_id"]

    res_get_forecast = client.get(f"/api/intelligence/forecast/{forecast_id}")
    assert res_get_forecast.status_code == 200
    assert res_get_forecast.json()["forecast_id"] == forecast_id

    res_missing_fc = client.get("/api/intelligence/forecast/missing-id")
    assert res_missing_fc.status_code == 404
