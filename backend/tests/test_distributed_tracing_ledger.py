"""Tests for durable distributed trace correlation store, bounded retention & causal DAG checks."""

from datetime import datetime, timedelta, timezone

import pytest

from app.services.distributed_tracing_ledger import CausalCycleError, DistributedTracingLedger


def test_trace_persistence_bounds_and_cycle_guard(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'trace.db'}"
    t0 = datetime(2026, 12, 31, 10, 0, tzinfo=timezone.utc)
    l1 = DistributedTracingLedger(database_url=db_url, max_spans_per_trace=3)

    l1.record_span(trace_id="TR-1", span_id="S1", service_name="api", operation="ingest", duration_ms=12.5, started_at=t0)
    with pytest.raises(CausalCycleError):
        l1.record_span(trace_id="TR-1", span_id="S-SELF", parent_span_id="S-SELF", service_name="api", operation="loop", duration_ms=1.0, started_at=t0)

    for i in range(2, 6):
        l1.record_span(
            trace_id="TR-1",
            span_id=f"S{i}",
            parent_span_id=f"S{i-1}",
            service_name="worker",
            operation=f"step-{i}",
            duration_ms=float(i),
            started_at=t0 + timedelta(seconds=i),
        )

    # Restart simulation: trace survives and is capped at max_spans_per_trace=3.
    l2 = DistributedTracingLedger(database_url=db_url, max_spans_per_trace=3)
    spans = l2.get_trace("TR-1")
    assert len(spans) == 3
    assert [s["span_id"] for s in spans] == ["S3", "S4", "S5"]
