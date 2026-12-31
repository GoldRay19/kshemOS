"""Tests for durable DR backup verification, RTO/RPO SLA evaluation & restore drill receipts."""

import pytest
from sqlalchemy import update

from app.services.disaster_recovery_ledger import (
    BackupIntegrityError,
    DRBackupSnapshotRow,
    DisasterRecoveryLedger,
)


def test_backup_verification_rto_rpo_and_restart_durability(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'dr.db'}"
    l1 = DisasterRecoveryLedger(database_url=db_url)
    snap = l1.register_backup(
        region="ap-south-1",
        manifest={"tables": ["incidents", "evidence"], "version": 3},
        size_bytes=4096,
        rpo_minutes=10.0,
        created_by="backup-bot",
    )
    sid = snap["snapshot_id"]
    assert l1.verify_backup(sid)["verified"] is True

    receipt = l1.record_restore_drill(snapshot_id=sid, rto_minutes=18.5, target_rto_minutes=30.0, target_rpo_minutes=15.0, executed_by="sre-1")
    assert receipt["sla_met"] is True

    l2 = DisasterRecoveryLedger(database_url=db_url)
    receipts = l2.list_restore_receipts(snapshot_id=sid)
    assert len(receipts) == 1
    assert receipts[0]["receipt_sha256"] == receipt["receipt_sha256"]

    # Tampering with stored manifest must fail verification and block restore drills.
    with l2._open_session() as session:
        session.execute(update(DRBackupSnapshotRow).where(DRBackupSnapshotRow.snapshot_id == sid).values(manifest_json='{"tampered":true}'))
        session.commit()
    assert l2.verify_backup(sid)["verified"] is False
    with pytest.raises(BackupIntegrityError):
        l2.record_restore_drill(snapshot_id=sid, rto_minutes=5.0)
