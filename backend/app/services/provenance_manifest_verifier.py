"""C2PA-style provenance manifest signing and deterministic verification for uploaded media.

Distinguishes clearly between:
- `verified`: manifest schema, trusted signer, signature, and SHA-256 content binding all pass.
- `tampered`: manifest present, but content hash, signature, or required metadata failed verification.
- `unattributed`: no manifest present or signer is not in the trusted signer registry.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timezone
from typing import Any

SUPPORTED_MANIFEST_VERSIONS = {"1.0"}


def _canonical_manifest_bytes(payload: dict[str, Any]) -> bytes:
    canonical = {
        "version": str(payload["version"]),
        "signer_id": str(payload["signer_id"]),
        "timestamp": str(payload["timestamp"]),
        "content_sha256": str(payload["content_sha256"]).lower(),
    }
    return json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sign_media_manifest(
    media_bytes: bytes,
    *,
    signer_id: str,
    secret_key: str,
    timestamp: str | None = None,
    version: str = "1.0",
) -> dict[str, Any]:
    """Create a deterministic HMAC-SHA256 provenance manifest bound to `media_bytes`."""
    if not signer_id or not signer_id.strip():
        raise ValueError("signer_id is required.")
    if not secret_key or len(secret_key) < 16:
        raise ValueError("secret_key must be at least 16 characters.")
    if version not in SUPPORTED_MANIFEST_VERSIONS:
        raise ValueError(f"Unsupported manifest version: {version!r}")

    ts = timestamp or datetime.now(timezone.utc).isoformat()
    payload = {
        "version": version,
        "signer_id": signer_id.strip(),
        "timestamp": ts,
        "content_sha256": _sha256_hex(media_bytes),
    }
    signature = hmac.new(
        secret_key.encode("utf-8"),
        _canonical_manifest_bytes(payload),
        hashlib.sha256,
    ).hexdigest()
    return {**payload, "signature": signature}


def verify_media_manifest(
    media_bytes: bytes,
    manifest: dict[str, Any] | None,
    *,
    trusted_signers: dict[str, str],
) -> dict[str, Any]:
    """Verify an embedded provenance manifest against uploaded media bytes."""
    actual_hash = _sha256_hex(media_bytes)

    if manifest is None:
        return {
            "verdict": "unattributed",
            "reason": "missing_manifest",
            "actual_content_sha256": actual_hash,
            "manifest_content_sha256": None,
            "signer_id": None,
            "signature_valid": False,
            "content_binding_valid": False,
        }

    if not isinstance(manifest, dict):
        return {
            "verdict": "tampered",
            "reason": "malformed_manifest",
            "actual_content_sha256": actual_hash,
            "manifest_content_sha256": None,
            "signer_id": None,
            "signature_valid": False,
            "content_binding_valid": False,
        }

    version = str(manifest.get("version") or "").strip()
    signer_id = str(manifest.get("signer_id") or "").strip()
    timestamp = str(manifest.get("timestamp") or "").strip()
    claimed_hash = str(manifest.get("content_sha256") or "").strip().lower()
    claimed_sig = str(manifest.get("signature") or "").strip().lower()

    if not all([version, signer_id, timestamp, claimed_hash, claimed_sig]):
        return {
            "verdict": "tampered",
            "reason": "incomplete_manifest_schema",
            "actual_content_sha256": actual_hash,
            "manifest_content_sha256": claimed_hash or None,
            "signer_id": signer_id or None,
            "signature_valid": False,
            "content_binding_valid": False,
        }

    if version not in SUPPORTED_MANIFEST_VERSIONS:
        return {
            "verdict": "tampered",
            "reason": f"unsupported_version:{version}",
            "actual_content_sha256": actual_hash,
            "manifest_content_sha256": claimed_hash,
            "signer_id": signer_id,
            "signature_valid": False,
            "content_binding_valid": False,
        }

    try:
        datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError:
        return {
            "verdict": "tampered",
            "reason": "invalid_timestamp",
            "actual_content_sha256": actual_hash,
            "manifest_content_sha256": claimed_hash,
            "signer_id": signer_id,
            "signature_valid": False,
            "content_binding_valid": False,
        }

    secret_key = trusted_signers.get(signer_id)
    if not secret_key:
        return {
            "verdict": "unattributed",
            "reason": "untrusted_or_unknown_signer",
            "actual_content_sha256": actual_hash,
            "manifest_content_sha256": claimed_hash,
            "signer_id": signer_id,
            "signature_valid": False,
            "content_binding_valid": hmac.compare_digest(actual_hash, claimed_hash),
        }

    expected_sig = hmac.new(
        secret_key.encode("utf-8"),
        _canonical_manifest_bytes(
            {
                "version": version,
                "signer_id": signer_id,
                "timestamp": timestamp,
                "content_sha256": claimed_hash,
            }
        ),
        hashlib.sha256,
    ).hexdigest()

    content_binding_valid = hmac.compare_digest(actual_hash, claimed_hash)
    signature_valid = hmac.compare_digest(expected_sig, claimed_sig)

    if not content_binding_valid:
        verdict = "tampered"
        reason = "content_hash_mismatch"
    elif not signature_valid:
        verdict = "tampered"
        reason = "invalid_signature"
    else:
        verdict = "verified"
        reason = "manifest_and_content_verified"

    return {
        "verdict": verdict,
        "reason": reason,
        "actual_content_sha256": actual_hash,
        "manifest_content_sha256": claimed_hash,
        "signer_id": signer_id,
        "timestamp": timestamp,
        "version": version,
        "signature_valid": signature_valid,
        "content_binding_valid": content_binding_valid,
    }
