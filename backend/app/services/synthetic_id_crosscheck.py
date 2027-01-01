"""Multi-signal synthetic-identity and document-liveness cross-check pipeline.

Validates PAN format, Aadhaar Verhoeff checksum, DOB consistency across documents,
provider-backed liveness status (never fabricating liveness success), and hashed
cross-account identifier reuse indicators without exposing raw PAN/Aadhaar values.
"""

from __future__ import annotations

import hashlib
import re
from datetime import date
from typing import Any

PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
AADHAAR_RE = re.compile(r"^[2-9][0-9]{11}$")

_VERHOEFF_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_VERHOEFF_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)


def _verhoeff_valid(number: str) -> bool:
    checksum = 0
    for idx, ch in enumerate(reversed(number)):
        checksum = _VERHOEFF_D[checksum][_VERHOEFF_P[idx % 8][int(ch)]]
    return checksum == 0


def _digest_id(value: str) -> str:
    return hashlib.sha256(value.strip().upper().encode("utf-8")).hexdigest()[:16]


def _parse_dob(raw: Any) -> date | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip()[:10])
    except ValueError:
        return None


def cross_check_synthetic_identity(
    *,
    account_id: str,
    pan: str | None = None,
    aadhaar: str | None = None,
    dob_declared: str | None = None,
    dob_document: str | None = None,
    liveness_status: str = "unavailable",
    liveness_evidence_ref: str | None = None,
    existing_index: dict[str, set[str]] | None = None,
) -> dict[str, Any]:
    """Run structural checksum, DOB consistency, liveness, and reuse checks."""
    if not account_id or not account_id.strip():
        raise ValueError("account_id is required.")

    signals: list[str] = []
    score = 0
    checks: dict[str, str] = {}

    if pan is not None and pan.strip():
        norm_pan = pan.strip().upper()
        if PAN_RE.match(norm_pan):
            checks["pan_format"] = "valid"
        else:
            checks["pan_format"] = "invalid"
            signals.append("invalid_pan_format")
            score += 25
    else:
        checks["pan_format"] = "missing"

    if aadhaar is not None and aadhaar.strip():
        norm_aadhaar = re.sub(r"\s+", "", aadhaar.strip())
        if AADHAAR_RE.match(norm_aadhaar) and _verhoeff_valid(norm_aadhaar):
            checks["aadhaar_checksum"] = "valid"
        else:
            checks["aadhaar_checksum"] = "invalid"
            signals.append("invalid_aadhaar_checksum")
            score += 30
    else:
        checks["aadhaar_checksum"] = "missing"

    d_decl = _parse_dob(dob_declared)
    d_doc = _parse_dob(dob_document)
    if d_decl and d_doc:
        if d_decl == d_doc:
            checks["dob_consistency"] = "match"
        else:
            checks["dob_consistency"] = "mismatch"
            signals.append("dob_mismatch")
            score += 30
    else:
        checks["dob_consistency"] = "incomplete"

    norm_live = (liveness_status or "unavailable").strip().lower()
    if norm_live == "passed" and liveness_evidence_ref and liveness_evidence_ref.strip():
        checks["document_liveness"] = "verified"
    elif norm_live == "passed":
        checks["document_liveness"] = "unavailable"
        signals.append("liveness_evidence_missing")
        score += 15
    elif norm_live == "failed":
        checks["document_liveness"] = "failed"
        signals.append("liveness_failed")
        score += 35
    else:
        checks["document_liveness"] = "unavailable"

    collisions: list[str] = []
    if existing_index:
        for label, raw_val in (("pan", pan), ("aadhaar", aadhaar)):
            if not raw_val or not raw_val.strip():
                continue
            cleaned = re.sub(r"\s+", "", raw_val.strip()).upper()
            key = f"{label}:{_digest_id(cleaned)}"
            owners = existing_index.get(key, set())
            if any(o != account_id.strip() for o in owners):
                collisions.append(label)
                signals.append(f"synthetic_reuse_{label}")
                score += 35

    final_score = min(100, score)
    if final_score >= 60:
        risk_band = "high"
    elif final_score >= 25:
        risk_band = "medium"
    else:
        risk_band = "low"

    return {
        "account_id": account_id.strip(),
        "risk_score": final_score,
        "risk_band": risk_band,
        "checks": checks,
        "signals": signals,
        "reused_identifier_types": collisions,
        "assessment_note": (
            "Cross-check findings are risk indicators requiring analyst review; raw PAN/Aadhaar "
            "values are never included in this report."
        ),
    }
