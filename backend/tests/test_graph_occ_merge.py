import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.graph_occ_merge import (  # noqa: E402
    compute_version_etag,
    merge_disjoint_edge_sets,
)


def test_disjoint_edge_merge_reconciles_stale_version_deterministically():
    current = [{"source": "A", "target": "B", "relationship_type": "UPI_TRANSFER", "amount": 500}]
    incoming = [
        {"source": "C", "target": "D", "relationship_type": "UPI_TRANSFER", "amount": 900},
        {"source": "A", "target": "B", "relationship_type": "UPI_TRANSFER", "amount": 500},
    ]

    result = merge_disjoint_edge_sets(
        current_edges=current,
        incoming_edges=incoming,
        current_version=5,
        expected_version=4,
        allow_disjoint_merge=True,
    )
    assert result["status"] == "merged"
    assert result["stale_reconciled"] is True
    assert result["version"] == 6
    assert result["etag"] == compute_version_etag(6)
    assert result["added_count"] == 1
    assert result["duplicates_ignored"] == 1
    assert len(result["merged_edges"]) == 2


def test_overlapping_conflicting_edge_and_strict_stale_version_return_conflict():
    current = [{"source": "A", "target": "B", "relationship_type": "UPI_TRANSFER", "amount": 500}]
    conflicting = [{"source": "A", "target": "B", "relationship_type": "UPI_TRANSFER", "amount": 999}]

    conflict = merge_disjoint_edge_sets(
        current_edges=current,
        incoming_edges=conflicting,
        current_version=5,
        expected_version=5,
    )
    assert conflict["status"] == "conflict"
    assert conflict["reason"] == "overlapping_edge_conflict"
    assert len(conflict["conflicts"]) == 1

    strict_stale = merge_disjoint_edge_sets(
        current_edges=current,
        incoming_edges=[{"source": "X", "target": "Y", "relationship_type": "UPI_TRANSFER"}],
        current_version=5,
        expected_version=3,
        allow_disjoint_merge=False,
    )
    assert strict_stale["status"] == "conflict"
    assert strict_stale["reason"] == "stale_version"
    assert strict_stale["actual_version"] == 5
