"""Regression test: crypto freeze-notice endpoint requires authentication (#1435)."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers import crypto_tracer
from app.security import Principal, get_current_principal


def test_freeze_notice_requires_auth():
    """Anonymous POST /api/crypto/freeze-notice must return 401."""
    test_app = FastAPI()
    test_app.include_router(crypto_tracer.router)
    client = TestClient(test_app)

    resp = client.post(
        "/api/crypto/freeze-notice",
        json={
            "trace_result": {
                "indian_mule_account": "ACC-123",
                "indian_mule_ifsc": "ICIC0001234",
                "ncrp_ack_number": "NCRP-2026-001",
                "asset": "USDT",
                "hops": [],
            },
            "investigating_officer": "IO Test",
            "police_station": "Cyber Crime PS",
            "officer_email": "cyber@police.gov.in",
            "target_vasp_name": "Test Exchange",
            "target_vasp_email": "legal@test-exchange.com",
        },
    )
    assert resp.status_code == 401


def test_freeze_notice_requires_valid_principal():
    """Authenticated officer can generate freeze notice."""
    test_app = FastAPI()
    test_app.include_router(crypto_tracer.router)
    test_app.dependency_overrides[get_current_principal] = lambda: Principal(
        role="officer", subject="OFF-001", officer_id="OFF-001"
    )
    client = TestClient(test_app)

    resp = client.post(
        "/api/crypto/freeze-notice",
        json={
            "trace_result": {
                "indian_mule_account": "ACC-123",
                "indian_mule_ifsc": "ICIC0001234",
                "ncrp_ack_number": "NCRP-2026-001",
                "asset": "USDT",
                "hops": [],
            },
            "investigating_officer": "IO Test",
            "police_station": "Cyber Crime PS",
            "officer_email": "cyber@police.gov.in",
            "target_vasp_name": "Test Exchange",
            "target_vasp_email": "legal@test-exchange.com",
        },
    )
    assert resp.status_code == 200
