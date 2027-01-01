import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.synthetic_id_crosscheck import (  # noqa: E402
    _digest_id,
    cross_check_synthetic_identity,
)


def test_flags_invalid_checksum_dob_mismatch_liveness_and_reuse():
    pan = "ABCDE1234F"
    existing = {f"pan:{_digest_id(pan)}": {"acct-existing"}}

    result = cross_check_synthetic_identity(
        account_id="acct-new",
        pan=pan,
        aadhaar="234567890123",  # fails Verhoeff
        dob_declared="1995-04-10",
        dob_document="1992-08-19",
        liveness_status="passed",
        liveness_evidence_ref=None,  # missing provider evidence
        existing_index=existing,
    )

    assert result["risk_band"] == "high"
    assert result["checks"]["pan_format"] == "valid"
    assert result["checks"]["aadhaar_checksum"] == "invalid"
    assert result["checks"]["dob_consistency"] == "mismatch"
    assert result["checks"]["document_liveness"] == "unavailable"
    assert "synthetic_reuse_pan" in result["signals"]
    assert pan not in str(result)


def test_consistent_verified_identity_scores_low():
    result = cross_check_synthetic_identity(
        account_id="acct-clean",
        pan="ABCDE1234F",
        dob_declared="1994-05-12",
        dob_document="1994-05-12",
        liveness_status="passed",
        liveness_evidence_ref="LIVENESS-REF-42",
    )
    assert result["risk_band"] == "low"
    assert result["risk_score"] == 0
    assert result["checks"]["document_liveness"] == "verified"
