from datetime import datetime, timezone

from app.services import persistence
from app.services import job_recovery_ledger as ledger


def test_graceful_shutdown_releases_unfinished_jobs(tmp_path, monkeypatch):
    database = tmp_path / "graceful-shutdown.db"
    monkeypatch.setenv("PERSISTENCE_BACKEND", "sqlite")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database}")
    persistence.reset_engine_cache()

    try:
        job_id = ledger.create_job(checkpoint="step-2")
        claimed = ledger.claim_job(job_id, "worker-shutdown", 300)

        assert claimed is not None

        released = ledger.graceful_shutdown_worker(
            "worker-shutdown", grace_seconds=0
        )

        assert released == 1

        with persistence.get_session() as session:
            job = session.get(ledger.BackgroundJobRecoveryRecord, job_id)
            assert job.status == "pending"
            assert job.worker_id is None
            assert job.lease_expires_at is None
            assert job.checkpoint == "step-2"
    finally:
        persistence.reset_engine_cache()
