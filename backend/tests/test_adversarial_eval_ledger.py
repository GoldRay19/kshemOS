"""Tests for durable adversarial evaluation ledger, corpus pinning & drift gating."""

from datetime import datetime, timedelta, timezone

from app.services.adversarial_eval_ledger import AdversarialEvalLedger


def test_adversarial_corpus_pinning_drift_gate_and_restart(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'adv_eval.db'}"
    corpus = [{"id": i, "prompt": f"attack-{i}"} for i in range(10)]
    t0 = datetime(2026, 12, 31, 12, 0, tzinfo=timezone.utc)

    l1 = AdversarialEvalLedger(database_url=db_url)
    r1 = l1.record_run(model_version="v1", corpus_cases=corpus, passed_cases=9, evaluated_at=t0)
    assert r1["drift_blocked"] is False

    # Restart simulation: 20% drop against pinned corpus must trip drift gate.
    l2 = AdversarialEvalLedger(database_url=db_url)
    r2 = l2.record_run(model_version="v2", corpus_cases=corpus, passed_cases=7, max_drop=0.05, evaluated_at=t0 + timedelta(minutes=5))
    assert r2["corpus_sha256"] == r1["corpus_sha256"]
    assert r2["drift_blocked"] is True
    assert len(l2.list_runs(r1["corpus_sha256"])) == 2
