"""Tests for thread-safe Section 63 BSA affidavit ledger, concurrency & tamper detection."""

from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import update

from app.services.evidence_affidavit_ledger import EvidenceAffidavitLedger, EvidenceAffidavitRow


def test_affidavit_hash_chain_concurrency_and_tamper_detection(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'aff.db'}"
    l1 = EvidenceAffidavitLedger(database_url=db_url)

    def issue(i: int):
        return l1.issue_affidavit(
            case_id=f"C-{i}",
            artifact_sha256=f"{i:064x}",
            certifier_id="cmd-1",
            snapshot={"device": f"phone-{i}"},
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(issue, range(8)))

    l2 = EvidenceAffidavitLedger(database_url=db_url)
    check = l2.verify_chain()
    assert check["valid"] is True
    assert check["count"] == 8

    with l2._open_session() as session:
        session.execute(update(EvidenceAffidavitRow).where(EvidenceAffidavitRow.seq == 1).values(certifier_id="forged"))
        session.commit()
    assert l2.verify_chain()["valid"] is False
