"""Stale-source circuit breaker and deterministic fallback mirror switchover for threat feeds."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


def _parse_iso(raw: Any) -> datetime | None:
    if isinstance(raw, datetime):
        return raw.astimezone(timezone.utc) if raw.tzinfo else raw.replace(tzinfo=timezone.utc)
    if isinstance(raw, str) and raw.strip():
        try:
            dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
            return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def select_healthy_feed_source(
    sources: list[dict[str, Any]],
    *,
    ttl_seconds: float = 3600.0,
    reference_time: datetime | None = None,
) -> dict[str, Any]:
    """Trip circuit breaker on stale/unhealthy feeds and select the best healthy mirror."""
    if ttl_seconds <= 0:
        raise ValueError("ttl_seconds must be positive.")

    ref_dt = reference_time or datetime.now(timezone.utc)
    if ref_dt.tzinfo is None:
        ref_dt = ref_dt.replace(tzinfo=timezone.utc)

    evaluated: list[dict[str, Any]] = []
    healthy: list[dict[str, Any]] = []

    for src in sources or []:
        if not isinstance(src, dict):
            continue
        source_id = str(src.get("source_id") or "").strip()
        if not source_id:
            continue
        priority = int(src.get("priority", 10))
        is_primary = bool(src.get("is_primary", False))
        last_updated = _parse_iso(src.get("last_updated"))
        reachable = bool(src.get("reachable", True))

        if last_updated is None:
            age_seconds = None
            is_stale = True
        else:
            age_seconds = round(max(0.0, (ref_dt - last_updated).total_seconds()), 2)
            is_stale = age_seconds > ttl_seconds

        circuit_state = "open" if (is_stale or not reachable) else "closed"
        reason = "healthy" if circuit_state == "closed" else ("unreachable" if not reachable else "ttl_exceeded_stale")

        entry = {
            "source_id": source_id,
            "is_primary": is_primary,
            "priority": priority,
            "age_seconds": age_seconds,
            "stale": is_stale,
            "reachable": reachable,
            "circuit_state": circuit_state,
            "reason": reason,
        }
        evaluated.append(entry)
        if circuit_state == "closed":
            healthy.append(entry)

    healthy.sort(key=lambda s: (-int(s["is_primary"]), s["priority"], s["age_seconds"] or 0.0, s["source_id"]))
    selected = healthy[0] if healthy else None
    failover_used = bool(selected and not selected["is_primary"])

    return {
        "status": "failover" if failover_used else ("healthy" if selected else "unavailable"),
        "selected_source": selected["source_id"] if selected else None,
        "failover_used": failover_used,
        "stale": selected is None,
        "ttl_seconds": ttl_seconds,
        "sources": evaluated,
    }
