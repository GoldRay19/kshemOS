"""Optimistic Concurrency Control (OCC) diagnostics and deterministic disjoint edge merge."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def compute_version_etag(version: int) -> str:
    return f'"graph-v{int(version)}"'


def _edge_key(edge: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(edge.get("source") or "").strip(),
        str(edge.get("target") or "").strip(),
        str(edge.get("relationship_type") or "UPI_TRANSFER").strip().upper(),
    )


def _canonical_edge_digest(edge: dict[str, Any]) -> str:
    raw = json.dumps(edge, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def merge_disjoint_edge_sets(
    *,
    current_edges: list[dict[str, Any]],
    incoming_edges: list[dict[str, Any]],
    current_version: int,
    expected_version: int,
    allow_disjoint_merge: bool = True,
) -> dict[str, Any]:
    """Merge non-overlapping edge additions deterministically under OCC version checks.

    Never silently overwrites conflicting edges. Rejects stale versions when
    `allow_disjoint_merge` is False or when any overlapping edge key diverges.
    """
    if current_version < 0 or expected_version < 0:
        raise ValueError("Graph versions cannot be negative.")

    stale = expected_version != current_version
    current_map: dict[tuple[str, str, str], dict[str, Any]] = {}
    for edge in current_edges or []:
        if isinstance(edge, dict):
            current_map[_edge_key(edge)] = edge

    merged_map = dict(current_map)
    added: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    duplicates_ignored = 0

    for edge in incoming_edges or []:
        if not isinstance(edge, dict):
            continue
        key = _edge_key(edge)
        if not key[0] or not key[1]:
            continue
        if key not in current_map:
            merged_map[key] = edge
            added.append(edge)
        else:
            existing = current_map[key]
            if _canonical_edge_digest(existing) == _canonical_edge_digest(edge):
                duplicates_ignored += 1
            else:
                conflicts.append(
                    {
                        "edge_key": list(key),
                        "existing": existing,
                        "incoming": edge,
                    }
                )

    if stale and not allow_disjoint_merge:
        return {
            "status": "conflict",
            "reason": "stale_version",
            "expected_version": expected_version,
            "actual_version": current_version,
            "etag": compute_version_etag(current_version),
            "conflicts": conflicts,
            "added_count": 0,
            "merged_edges": list(current_map.values()),
        }

    if conflicts:
        return {
            "status": "conflict",
            "reason": "overlapping_edge_conflict",
            "expected_version": expected_version,
            "actual_version": current_version,
            "etag": compute_version_etag(current_version),
            "conflicts": conflicts,
            "added_count": 0,
            "merged_edges": list(current_map.values()),
        }

    sorted_merged = [merged_map[k] for k in sorted(merged_map.keys())]
    new_version = current_version + (1 if added else 0)
    return {
        "status": "merged" if added else "unchanged",
        "stale_reconciled": bool(stale and added),
        "previous_version": current_version,
        "version": new_version,
        "etag": compute_version_etag(new_version),
        "added_count": len(added),
        "duplicates_ignored": duplicates_ignored,
        "conflicts": [],
        "merged_edges": sorted_merged,
    }
