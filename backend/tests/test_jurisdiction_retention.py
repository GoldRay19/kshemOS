"""Focused unit tests for bounded FIFO retention and snapshot isolation in jurisdiction service."""

from app.services import jurisdiction


def test_prune_fifo_dict_evicts_oldest_entries():
    store = {f"PDF-{i}": b"data" for i in range(5)}
    jurisdiction._prune_fifo_dict(store, 3)
    assert list(store.keys()) == ["PDF-2", "PDF-3", "PDF-4"]


def test_take_snapshot_returns_isolated_deepcopy_and_bounds_length():
    with jurisdiction._lock:
        saved = list(jurisdiction._snapshots)
        jurisdiction._snapshots.clear()
        try:
            snap = jurisdiction._take_snapshot_internal("tester", "summary", "standard")
            snap["change_summary"] = "mutated"
            stored = jurisdiction.get_snapshot(snap["snapshot_id"])
            assert stored is not None
            assert stored["change_summary"] == "summary"

            for idx in range(jurisdiction.MAX_SNAPSHOTS + 5):
                jurisdiction._take_snapshot_internal("tester", f"s-{idx}", "standard")
            assert len(jurisdiction._snapshots) == jurisdiction.MAX_SNAPSHOTS
        finally:
            jurisdiction._snapshots.clear()
            jurisdiction._snapshots.extend(saved)
