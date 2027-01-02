import pytest

from app.services.audit_pii_scrubber import (
    scrub_audit_payload,
    scrub_audit_text,
    validate_audit_event,
)


def test_redacts_identifiers_in_nested_objects_and_lists():
    result = scrub_audit_payload({
        "action": "case_viewed",
        "resource_type": "case",
        "metadata": {
            "message": "नाम: Rani, phone +91 98765 43210, mail rani@example.in",
            "documents": [
                {"summary": "Aadhaar 2345-6789-0123 and PAN ABCDE1234F"},
                {"status": "reviewed"},
            ],
        },
    })

    rendered = str(result)
    for value in ("98765 43210", "rani@example.in", "2345-6789-0123", "ABCDE1234F"):
        assert value not in rendered
    assert "case_viewed" in rendered
    assert "reviewed" in rendered
    assert "नाम: Rani" in rendered


def test_preserves_non_pii_operational_metadata():
    event = validate_audit_event({
        "action": "evidence_download",
        "resource_type": "evidence",
        "outcome": "success",
        "metadata": {"case_id": "INC-123", "bytes": 2048, "verified": True},
    })

    assert event["action"] == "evidence_download"
    assert event["metadata"] == {"case_id": "INC-123", "bytes": 2048, "verified": True}


def test_scrubs_pii_from_unicode_text_and_keeps_surrounding_text():
    value = scrub_audit_text("ग्राहक 9876543210 ने user@example.org से संपर्क किया")
    assert "9876543210" not in value
    assert "user@example.org" not in value
    assert "ग्राहक" in value
    assert "संपर्क किया" in value


def test_schema_and_size_limits_fail_closed():
    with pytest.raises(ValueError, match="action"):
        validate_audit_event({"action": "", "resource_type": "case"})
    with pytest.raises(ValueError, match="outcome"):
        validate_audit_event({
            "action": "read", "resource_type": "case", "outcome": "maybe"
        })
    with pytest.raises(ValueError, match="too many fields"):
        scrub_audit_payload({"metadata": {str(index): index for index in range(101)}})
    oversized = {f"field_{index}": "x" * 2_000 for index in range(10)}
    with pytest.raises(ValueError, match="16 KB"):
        scrub_audit_payload(oversized)


def test_existing_audit_sanitizers_scrub_free_text_before_storage():
    from app.services.audit import sanitize_metadata as sanitize_memory_metadata
    from app.services.audit_ledger_db import sanitize_metadata as sanitize_db_metadata

    payload = {"summary": "Call from 9876543210 reported by caller@example.in"}
    for sanitizer in (sanitize_memory_metadata, sanitize_db_metadata):
        safe = sanitizer(payload)
        assert "9876543210" not in safe["summary"]
        assert "caller@example.in" not in safe["summary"]
