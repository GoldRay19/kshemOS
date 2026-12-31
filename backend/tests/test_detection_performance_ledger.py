"""Tests for durable detection performance telemetry ledger & regression gates."""

import pytest

from app.services.detection_performance_ledger import DetectionPerformanceLedger


def test_detection_performance_regression_gate_and_restart(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'det_perf.db'}"
    l1 = DetectionPerformanceLedger(database_url=db_url)
    ok = l1.record_window(model_version="v1", tp=90, fp=5, tn=95, fn=10, min_f1=0.85, max_fpr=0.1)
    assert ok["regression_alert"] is False
    bad = l1.record_window(model_version="v2", tp=40, fp=30, tn=70, fn=60, min_f1=0.85, max_fpr=0.1)
    assert bad["regression_alert"] is True

    with pytest.raises(ValueError):
        l1.record_window(model_version="v3", tp=-1, fp=0, tn=0, fn=0)

    l2 = DetectionPerformanceLedger(database_url=db_url)
    assert len(l2.list_windows()) == 2
    assert l2.list_windows(model_version="v2")[0]["regression_alert"] is True
