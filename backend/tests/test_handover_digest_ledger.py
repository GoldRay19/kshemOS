"""Tests for persistent shift-handover digest ledger, acknowledgment gates & integrity checks."""

import pytest

from app.services.handover_digest_ledger import (
    HandoverAlreadyAcknowledgedError,
    HandoverDigestLedger,
)


def test_handover_digest_seal_ack_and_restart_durability(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'handover.db'}"
    l1 = HandoverDigestLedger(database_url=db_url)
    sealed = l1.seal_digest(
        outgoing_officer="off-a",
        unresolved_cases=[{"incident_id": "INC-1", "priority": "P0"}],
    )
    did = sealed["digest_id"]

    with pytest.raises(ValueError, match="distinct"):
        l1.acknowledge_digest(digest_id=did, incoming_officer="off-a")

    ack = l1.acknowledge_digest(digest_id=did, incoming_officer="off-b")
    assert ack["status"] == "ACKNOWLEDGED"

    # Restart simulation: ack state and SHA-256 integrity persist cleanly.
    l2 = HandoverDigestLedger(database_url=db_url)
    check = l2.verify_digest(did)
    assert check["verified"] is True
    assert check["incoming_officer"] == "off-b"
    with pytest.raises(HandoverAlreadyAcknowledgedError):
        l2.acknowledge_digest(digest_id=did, incoming_officer="off-c")
