import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.provenance_manifest_verifier import (  # noqa: E402
    sign_media_manifest,
    verify_media_manifest,
)

SIGNER_KEY = "unit-test-signer-secret-key-123456"
TRUSTED = {"kshemos-camera-01": SIGNER_KEY}


def test_valid_manifest_returns_verified():
    media = b"original-evidence-image-bytes"
    manifest = sign_media_manifest(
        media,
        signer_id="kshemos-camera-01",
        secret_key=SIGNER_KEY,
        timestamp="2027-01-01T10:00:00Z",
    )
    res = verify_media_manifest(media, manifest, trusted_signers=TRUSTED)
    assert res["verdict"] == "verified"
    assert res["signature_valid"] is True
    assert res["content_binding_valid"] is True


def test_tampered_media_and_modified_metadata_return_tampered():
    media = b"original-evidence-image-bytes"
    manifest = sign_media_manifest(
        media,
        signer_id="kshemos-camera-01",
        secret_key=SIGNER_KEY,
        timestamp="2027-01-01T10:00:00Z",
    )

    tampered_bytes = verify_media_manifest(b"modified-bytes", manifest, trusted_signers=TRUSTED)
    assert tampered_bytes["verdict"] == "tampered"
    assert tampered_bytes["reason"] == "content_hash_mismatch"
    assert tampered_bytes["content_binding_valid"] is False

    bad_sig_manifest = {**manifest, "timestamp": "2027-01-01T11:00:00Z"}
    tampered_meta = verify_media_manifest(media, bad_sig_manifest, trusted_signers=TRUSTED)
    assert tampered_meta["verdict"] == "tampered"
    assert tampered_meta["reason"] == "invalid_signature"
    assert tampered_meta["signature_valid"] is False


def test_missing_manifest_and_untrusted_signer_return_unattributed():
    media = b"citizen-upload-bytes"
    missing = verify_media_manifest(media, None, trusted_signers=TRUSTED)
    assert missing["verdict"] == "unattributed"
    assert missing["reason"] == "missing_manifest"

    unknown_manifest = sign_media_manifest(
        media,
        signer_id="unknown-device",
        secret_key="other-secret-key-987654321",
        timestamp="2027-01-01T10:00:00Z",
    )
    untrusted = verify_media_manifest(media, unknown_manifest, trusted_signers=TRUSTED)
    assert untrusted["verdict"] == "unattributed"
    assert untrusted["reason"] == "untrusted_or_unknown_signer"


def test_unsupported_version_fails_verification():
    media = b"sample-bytes"
    manifest = sign_media_manifest(
        media,
        signer_id="kshemos-camera-01",
        secret_key=SIGNER_KEY,
        timestamp="2027-01-01T10:00:00Z",
    )
    manifest["version"] = "9.9"
    res = verify_media_manifest(media, manifest, trusted_signers=TRUSTED)
    assert res["verdict"] == "tampered"
    assert "unsupported_version" in res["reason"]
