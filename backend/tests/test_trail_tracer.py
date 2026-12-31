"""Focused unit tests for cycle-safe bounded traversal and edge validation in trail_tracer."""

import pytest

from app.services.trail_tracer import (
    build_graph_from_transactions,
    trace_bounded_trails,
    validate_transaction_edge,
)


def test_validate_transaction_edge_rejects_invalid_amounts_and_latencies():
    with pytest.raises(ValueError):
        validate_transaction_edge({"source": "A", "target": "B", "amount": -10, "latency_seconds": 5})
    with pytest.raises(ValueError):
        validate_transaction_edge({"source": "A", "target": "B", "amount": float("nan"), "latency_seconds": 5})
    with pytest.raises(ValueError):
        validate_transaction_edge({"source": "A", "target": "B", "amount": 100, "latency_seconds": -1})
    with pytest.raises(ValueError):
        validate_transaction_edge({"source": "", "target": "B", "amount": 100, "latency_seconds": 1})


def test_trace_bounded_trails_handles_cycles_and_truncation():
    txs = [
        {"source": "A", "target": "B", "amount": 500, "latency_seconds": 10},
        {"source": "B", "target": "C", "amount": 400, "latency_seconds": 10},
        {"source": "C", "target": "A", "amount": 300, "latency_seconds": 10},
    ]
    graph = build_graph_from_transactions(txs)
    res = trace_bounded_trails(graph, "A", max_hops=4, max_paths=10)
    assert res["truncated"] is False
    assert ["A", "B", "C"] in res["paths"]
    assert all(len(p) == len(set(p)) for p in res["paths"])
