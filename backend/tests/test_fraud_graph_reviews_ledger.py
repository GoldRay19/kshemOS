"""Tests for persistent fraud graph review workflow, CAS & dual-signoff closure."""

import pytest

from app.services.fraud_graph_reviews_ledger import (
    FraudGraphReviewsLedger,
    ReviewConflictError,
    SelfSignoffForbiddenError,
)


def test_review_cas_dual_signoff_and_restart(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'fgr.db'}"
    l1 = FraudGraphReviewsLedger(database_url=db_url)
    rev = l1.open_review(case_id="C-1", entity_id="mule@okaxis", actor_id="analyst-1", risk_tier="high")
    rid = rev["review_id"]

    esc = l1.escalate(review_id=rid, actor_id="analyst-1", expected_version=1, note="Suspicious ring")
    assert esc["version"] == 2
    with pytest.raises(ReviewConflictError):
        l1.escalate(review_id=rid, actor_id="analyst-2", expected_version=1)

    with pytest.raises(SelfSignoffForbiddenError):
        l1.signoff_close(review_id=rid, signer_id="analyst-1")

    s1 = l1.signoff_close(review_id=rid, signer_id="sup-1")
    assert s1["status"] == "ESCALATED"

    l2 = FraudGraphReviewsLedger(database_url=db_url)
    s2 = l2.signoff_close(review_id=rid, signer_id="sup-2")
    assert s2["status"] == "CLOSED"
    assert any(a["to_status"] == "CLOSED" for a in l2.list_audit(rid))
