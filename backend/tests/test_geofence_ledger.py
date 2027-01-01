"""Tests for durable jurisdiction geofence versioning & polygon validation."""

import pytest

from app.services.geofence_ledger import GeofenceLedger, GeofenceValidationError


def test_geofence_validation_versioning_and_restart(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'geo.db'}"
    l1 = GeofenceLedger(database_url=db_url)
    bad = {"type": "Polygon", "coordinates": [[[200.0, 10.0], [201.0, 10.0], [201.0, 11.0]]]}
    with pytest.raises(GeofenceValidationError):
        l1.publish_geofence(geofence_id="GF-1", jurisdiction="MH-PUNE", polygon_geojson=bad)

    poly1 = {"type": "Polygon", "coordinates": [[[73.8, 18.5], [73.9, 18.5], [73.9, 18.6], [73.8, 18.5]]]}
    v1 = l1.publish_geofence(geofence_id="GF-1", jurisdiction="MH-PUNE", polygon_geojson=poly1, actor_id="cmd-1")
    v2 = l1.publish_geofence(geofence_id="GF-1", jurisdiction="MH-PUNE", polygon_geojson=poly1, actor_id="cmd-2")
    assert v1["version"] == 1
    assert v2["version"] == 2

    l2 = GeofenceLedger(database_url=db_url)
    hist = l2.list_history("GF-1")
    assert len(hist) == 2
    assert hist[0]["updated_by"] == "cmd-1"
    assert hist[1]["updated_by"] == "cmd-2"
