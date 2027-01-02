"""Bounded recursive PII scrubbing for structured audit events."""

from __future__ import annotations

import json
import math
import re
from typing import Any

MAX_DEPTH = 8
MAX_COLLECTION_ITEMS = 100
MAX_STRING_LENGTH = 2_000
MAX_EVENT_BYTES = 16_000
REDACTED = "[REDACTED]"

_PATTERNS = (
    ("EMAIL", re.compile(r"(?<![\w.+-])[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9](?:[A-Z0-9-]*[A-Z0-9])?(?:\.[A-Z0-9](?:[A-Z0-9-]*[A-Z0-9])?)+", re.IGNORECASE)),
    ("PAN", re.compile(r"(?<![A-Z0-9])[A-Z]{5}[0-9]{4}[A-Z](?![A-Z0-9])", re.IGNORECASE)),
    ("AADHAAR", re.compile(r"(?<!\d)[2-9]\d{3}(?:[ -]?\d{4}){2}(?!\d)")),
    ("PHONE", re.compile(r"(?<!\d)(?:(?:\+?91|0)[ -]?)?[6-9]\d(?:[ -]?\d){8}(?!\d)")),
)


def scrub_audit_text(value: str) -> str:
    """Redact common Indian citizen identifiers in arbitrary Unicode text."""
    if not isinstance(value, str):
        raise TypeError("audit text must be a string")

    result = value
    for kind, pattern in _PATTERNS:
        result = pattern.sub(f"[REDACTED_{kind}]", result)
    return result[:MAX_STRING_LENGTH]


def _sanitize(value: Any, depth: int = 0) -> Any:
    if depth > MAX_DEPTH:
        return "[TRUNCATED]"

    if isinstance(value, dict):
        if len(value) > MAX_COLLECTION_ITEMS:
            raise ValueError("audit object contains too many fields")
        clean: dict[str, Any] = {}
        for key, child in value.items():
            if not isinstance(key, str):
                raise ValueError("audit object keys must be strings")
            normalized_key = key[:100]
            clean[normalized_key] = _sanitize(child, depth + 1)
        return clean

    if isinstance(value, (list, tuple)):
        if len(value) > MAX_COLLECTION_ITEMS:
            raise ValueError("audit list contains too many items")
        return [_sanitize(item, depth + 1) for item in value]

    if isinstance(value, str):
        return scrub_audit_text(value)

    if isinstance(value, bool) or value is None or isinstance(value, int):
        return value

    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("audit numbers must be finite")
        return value

    raise ValueError(f"unsupported audit value type: {type(value).__name__}")


def scrub_audit_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate a JSON-like audit event and redact PII recursively.

    Operational fields are retained unchanged unless they contain recognizable
    PII. The serialized result is bounded before it is returned for persistence.
    """
    if not isinstance(payload, dict):
        raise TypeError("audit event must be an object")
    clean = _sanitize(payload)
    try:
        serialized = json.dumps(
            clean,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("audit event is not JSON serializable") from exc
    if len(serialized.encode("utf-8")) > MAX_EVENT_BYTES:
        raise ValueError("audit event exceeds the 16 KB limit")
    return clean


def validate_audit_event(event: dict[str, Any]) -> dict[str, Any]:
    """Validate the event envelope used by the audit preview endpoint."""
    if not isinstance(event, dict):
        raise TypeError("audit event must be an object")
    for field in ("action", "resource_type"):
        value = event.get(field)
        if not isinstance(value, str) or not value.strip() or len(value) > 100:
            raise ValueError(f"{field} must be a non-empty string of at most 100 characters")
    outcome = event.get("outcome", "success")
    if outcome not in {"success", "failure", "denied"}:
        raise ValueError("outcome must be success, failure, or denied")
    metadata = event.get("metadata", {})
    if not isinstance(metadata, dict):
        raise ValueError("metadata must be an object")
    normalized = {**event, "outcome": outcome, "metadata": metadata}
    return scrub_audit_payload(normalized)
