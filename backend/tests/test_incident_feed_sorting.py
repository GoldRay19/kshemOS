"""Regression coverage for incident feed sort order and pagination (#792)."""

import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import incidents


TOKEN = "synthetic-sorting-token-long-enough-123456789"


@pytest.fixture
def client(monkeypatch, isolated_incident_state):
    # Use the real bearer principal resolver and restrict this fixture to North Zone.
    monkeypatch.setenv(
        "KSHEMOS_ACCESS_TOKENS",
        json.dumps({
            TOKEN: {
                "subject": "sort-test-officer",
                "role": "supervisor",
                "jurisdictions": ["North Zone"],
            },
        }),
    )
    monkeypatch.setenv("KSHEMOS_API_TOKENS", "")
    return TestClient(app, headers={"Authorization": f"Bearer {TOKEN}"})


@pytest.fixture
def install_feed(client, monkeypatch):
    # Derive valid Incident payloads from the public create API so the response
    # model and field-level redaction are exercised by every sorted endpoint test.
    created = client.post(
        "/api/incidents",
        json={"category": "other", "description": "Synthetic sort fixture", "region": "North Zone"},
    )
    assert created.status_code == 201
    template = created.json()

    def install(*overrides):
        records = [
            {**template, "id": f"INC-{index:04}", **row}
            for index, row in enumerate(overrides, 1)
        ]
        monkeypatch.setattr(incidents, "get_feed", lambda: {
            "incidents": [dict(row) for row in records],
            "regions": ["North Zone", "South Zone"],
            "staffing": [
                {"region": "North Zone", "officers_on_duty": 1},
                {"region": "South Zone", "officers_on_duty": 2},
            ],
        })
        return records

    return install


def ids(client, **query):
    response = client.get("/api/incidents", params=query)
    assert response.status_code == 200, response.text
    return [row["id"] for row in response.json()["incidents"]]


@pytest.mark.parametrize(
    ("direction", "expected"),
    [
        ("asc", ["INC-A", "INC-C", "INC-B", "INC-MISSING-A", "INC-MISSING-B"]),
        ("desc", ["INC-B", "INC-A", "INC-C", "INC-MISSING-A", "INC-MISSING-B"]),
    ],
)
def test_updated_at_numeric_order_and_nulls_last(client, install_feed, direction, expected):
    install_feed(
        {"id": "INC-MISSING-B", "updated_at": None},
        {"id": "INC-C", "updated_at": 1000},
        {"id": "INC-B", "updated_at": 10000},
        {"id": "INC-MISSING-A", "updated_at": None},
        {"id": "INC-A", "updated_at": 1000},
    )
    assert ids(client, sort_by="updated_at", sort_order=direction) == expected


@pytest.mark.parametrize(
    ("direction", "expected"),
    [
        ("asc", ["INC-L", "INC-M", "INC-H", "INC-C-A", "INC-C-B"]),
        ("desc", ["INC-C-A", "INC-C-B", "INC-H", "INC-M", "INC-L"]),
    ],
)
def test_severity_uses_domain_ranks_and_id_ties(client, install_feed, direction, expected):
    install_feed(
        {"id": "INC-C-B", "severity": "critical"},
        {"id": "INC-M", "severity": "medium"},
        {"id": "INC-L", "severity": "low"},
        {"id": "INC-H", "severity": "high"},
        {"id": "INC-C-A", "severity": "critical"},
    )
    assert ids(client, sort_by="severity", sort_order=direction) == expected


@pytest.mark.parametrize(
    ("direction", "expected"),
    [
        ("asc", ["INC-FIRST-A", "INC-FIRST-B", "INC-LAST"]),
        ("desc", ["INC-LAST", "INC-FIRST-A", "INC-FIRST-B"]),
    ],
)
def test_created_at_uses_opened_at_epoch_milliseconds(client, install_feed, direction, expected):
    install_feed(
        {"id": "INC-FIRST-B", "opened_at": 1000},
        {"id": "INC-LAST", "opened_at": 10000},
        {"id": "INC-FIRST-A", "opened_at": 1000},
    )
    assert ids(client, sort_by="created_at", sort_order=direction) == expected


def test_filters_scopes_pagination_and_metadata_are_unchanged(client, install_feed):
    install_feed(
        {"id": "INC-NORTH-B", "region": "North Zone", "severity": "high",
         "status": "new", "category": "other", "updated_at": None},
        {"id": "INC-SOUTH", "region": "South Zone", "severity": "high",
         "status": "new", "category": "other", "updated_at": 9999},
        {"id": "INC-NORTH-A", "region": "North Zone", "severity": "high",
         "status": "new", "category": "other", "updated_at": 500},
        {"id": "INC-NORTH-C", "region": "North Zone", "severity": "high",
         "status": "new", "category": "other", "updated_at": 1000},
        {"id": "INC-OTHER-SEVERITY", "region": "North Zone", "severity": "low",
         "status": "new", "category": "other", "updated_at": 9000},
        {"id": "INC-OTHER-CATEGORY", "region": "North Zone", "severity": "high",
         "status": "new", "category": "scam_call", "updated_at": 8000},
    )
    options = {
        "sort_by": "updated_at", "sort_order": "desc",
        "status": "new", "severity": "high", "category": "other",
        "page_size": 2,
    }
    first = client.get("/api/incidents", params={**options, "page": 1})
    second = client.get("/api/incidents", params={**options, "page": 2})
    assert first.status_code == second.status_code == 200
    assert [row["id"] for row in first.json()["incidents"]] == [
        "INC-NORTH-C", "INC-NORTH-A",
    ]
    assert [row["id"] for row in second.json()["incidents"]] == ["INC-NORTH-B"]
    assert first.json()["pagination"] == {
        "page": 1, "page_size": 2, "total": 3, "total_pages": 2,
    }
    assert second.json()["pagination"] == {
        "page": 2, "page_size": 2, "total": 3, "total_pages": 2,
    }
    assert first.json()["regions"] == ["North Zone"]
    assert [s["region"] for s in first.json()["staffing"]] == ["North Zone"]


def test_existing_sort_validation_and_authentication(client, install_feed):
    install_feed({"id": "INC-1"})
    assert client.get("/api/incidents", params={"sort_by": "unsupported"}).status_code == 422
    assert client.get("/api/incidents", params={"page": 0}).status_code == 422
    assert client.get("/api/incidents", params={"sort_order": "random"}).status_code == 422
    assert TestClient(app).get("/api/incidents").status_code == 401
