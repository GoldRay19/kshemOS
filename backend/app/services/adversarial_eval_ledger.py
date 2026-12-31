"""Thread-safe persistent adversarial evaluation ledger with corpus digests & drift gate enforcement."""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, String, create_engine, select
from sqlalchemy.orm import Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from app.services.persistence import Base, get_session


class AdversarialEvalRunRow(Base):
    __tablename__ = "adversarial_eval_runs"
    __table_args__ = (Index("ix_adv_eval_corpus_ts", "corpus_sha256", "evaluated_at"),)

    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    corpus_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    total_cases: Mapped[int] = mapped_column(Integer, nullable=False)
    passed_cases: Mapped[int] = mapped_column(Integer, nullable=False)
    pass_rate: Mapped[float] = mapped_column(Float, nullable=False)
    drift_blocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    run_digest_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def compute_corpus_sha256(cases: list[dict[str, Any]]) -> str:
    canonical = json.dumps(cases, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class AdversarialEvalLedger:
    """Thread-safe, durable adversarial test-run ledger with corpus pinning and drift gating."""

    def __init__(self, database_url: str | None = None) -> None:
        self._lock = threading.RLock()
        self._engine = None
        self._session_factory = None
        self._schema_ready = False
        if database_url:
            connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
            self._engine = create_engine(database_url, connect_args=connect_args, future=True)
            self._session_factory = sessionmaker(bind=self._engine, autoflush=False, autocommit=False, expire_on_commit=False)
            self._ensure_schema()

    def _ensure_schema(self) -> None:
        tables = [AdversarialEvalRunRow.__table__]
        if self._engine is not None and self._schema_ready:
            return
        with self._lock:
            if self._schema_ready:
                return
            if self._engine is not None:
                Base.metadata.create_all(bind=self._engine, tables=tables)
            else:
                try:
                    with get_session() as session:
                        Base.metadata.create_all(bind=session.get_bind(), tables=tables)
                except RuntimeError:
                    self._engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool, future=True)
                    self._session_factory = sessionmaker(bind=self._engine, autoflush=False, autocommit=False, expire_on_commit=False)
                    Base.metadata.create_all(bind=self._engine, tables=tables)
            self._schema_ready = True

    def _open_session(self):
        self._ensure_schema()
        return self._session_factory() if self._session_factory is not None else get_session()

    def record_run(
        self,
        *,
        model_version: str,
        corpus_cases: list[dict[str, Any]],
        passed_cases: int,
        max_drop: float = 0.05,
        evaluated_at: Optional[datetime] = None,
    ) -> dict[str, Any]:
        total = len(corpus_cases)
        if total == 0 or not 0 <= passed_cases <= total:
            raise ValueError("Invalid corpus size or passed_cases count")
        now = _ensure_utc(evaluated_at or datetime.now(timezone.utc))
        corpus_hash = compute_corpus_sha256(corpus_cases)
        pass_rate = round(passed_cases / total, 4)
        with self._lock, self._open_session() as session:
            prev = session.execute(
                select(AdversarialEvalRunRow)
                .where(AdversarialEvalRunRow.corpus_sha256 == corpus_hash)
                .order_by(AdversarialEvalRunRow.evaluated_at.desc())
                .limit(1)
            ).scalar_one_or_none()
            drift_blocked = bool(prev is not None and (prev.pass_rate - pass_rate) > max_drop)
            run_id = f"ADV-{uuid.uuid4().hex[:10].upper()}"
            run_digest = hashlib.sha256(
                f"{run_id}|{model_version}|{corpus_hash}|{total}|{passed_cases}|{drift_blocked}".encode("utf-8")
            ).hexdigest()
            session.add(
                AdversarialEvalRunRow(
                    run_id=run_id,
                    model_version=model_version,
                    corpus_sha256=corpus_hash,
                    total_cases=total,
                    passed_cases=passed_cases,
                    pass_rate=pass_rate,
                    drift_blocked=drift_blocked,
                    run_digest_sha256=run_digest,
                    evaluated_at=now,
                )
            )
            session.commit()
        return {
            "run_id": run_id,
            "model_version": model_version,
            "corpus_sha256": corpus_hash,
            "pass_rate": pass_rate,
            "drift_blocked": drift_blocked,
            "run_digest_sha256": run_digest,
        }

    def list_runs(self, corpus_sha256: str | None = None) -> list[dict[str, Any]]:
        with self._lock, self._open_session() as session:
            stmt = select(AdversarialEvalRunRow).order_by(AdversarialEvalRunRow.evaluated_at.asc())
            if corpus_sha256 is not None:
                stmt = stmt.where(AdversarialEvalRunRow.corpus_sha256 == corpus_sha256)
            rows = session.execute(stmt).scalars().all()
            return [
                {
                    "run_id": r.run_id,
                    "model_version": r.model_version,
                    "corpus_sha256": r.corpus_sha256,
                    "pass_rate": r.pass_rate,
                    "drift_blocked": bool(r.drift_blocked),
                    "run_digest_sha256": r.run_digest_sha256,
                }
                for r in rows
            ]


adversarial_eval_ledger = AdversarialEvalLedger()
