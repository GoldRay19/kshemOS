"""Deterministic canary traffic splitter and SLA auto-rollback gate for model rollouts."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any


def route_canary_request(
    *,
    request_id: str,
    stable_version: str,
    canary_version: str,
    canary_percent: int,
) -> dict[str, Any]:
    """Deterministically assign a request to canary or stable using SHA-256 bucketing."""
    if not request_id or not request_id.strip():
        raise ValueError("request_id is required.")
    if not stable_version or not canary_version:
        raise ValueError("stable_version and canary_version are required.")
    if not (0 <= canary_percent <= 100):
        raise ValueError("canary_percent must be between 0 and 100.")

    bucket = int(hashlib.sha256(request_id.strip().encode("utf-8")).hexdigest()[:8], 16) % 100
    is_canary = bucket < canary_percent
    return {
        "request_id": request_id.strip(),
        "bucket": bucket,
        "canary_percent": canary_percent,
        "selected_track": "canary" if is_canary else "stable",
        "selected_version": canary_version if is_canary else stable_version,
    }


def evaluate_canary_sla_gate(
    *,
    model_id: str,
    stable_version: str,
    canary_version: str,
    canary_percent: int,
    error_rate: float | None,
    p95_latency_ms: float | None,
    max_error_rate: float = 0.02,
    max_p95_latency_ms: float = 500.0,
    audit_log: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Evaluate canary error/latency SLAs and auto-revert to stable on breach."""
    if not (0 <= canary_percent <= 100):
        raise ValueError("canary_percent must be between 0 and 100.")

    breaches: list[str] = []
    if error_rate is None or p95_latency_ms is None:
        breaches.append("missing_canary_health_metrics")
    else:
        if error_rate > max_error_rate:
            breaches.append(f"error_rate_exceeded:{error_rate:.4f}>{max_error_rate:.4f}")
        if p95_latency_ms > max_p95_latency_ms:
            breaches.append(f"latency_exceeded:{p95_latency_ms:.1f}ms>{max_p95_latency_ms:.1f}ms")

    now = datetime.now(timezone.utc).isoformat()
    rollback_triggered = bool(breaches) and canary_percent > 0
    decision = "auto_rollback" if rollback_triggered else ("hold_missing_metrics" if breaches else "healthy")
    active_version = stable_version if rollback_triggered else canary_version
    effective_percent = 0 if rollback_triggered else canary_percent

    audit_entry = {
        "action": "canary_auto_rollback" if rollback_triggered else "canary_sla_check",
        "model_id": model_id,
        "stable_version": stable_version,
        "canary_version": canary_version,
        "decision": decision,
        "breaches": breaches,
        "effective_canary_percent": effective_percent,
        "timestamp": now,
    }
    if audit_log is not None:
        audit_log.append(audit_entry)

    return {
        "model_id": model_id,
        "decision": decision,
        "rollback_triggered": rollback_triggered,
        "active_version": active_version,
        "effective_canary_percent": effective_percent,
        "breaches": breaches,
        "audit_entry": audit_entry,
    }
