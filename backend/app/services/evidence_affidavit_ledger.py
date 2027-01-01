"""Thread-safe persistent Section 63 BSA evidence affidavit ledger with hash-chained issuance."""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, Index, Integer, JSON, String, create_engine, select
from sqlalchemy.orm import Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from app.services.persistence import Base, get_session


class EvidenceAffidavitRow(Base):
    __tablename__ = "evidence_affidavit_ledger"
    __table_args__ = (Index("ix_ev_affidavit_case_seq", "case_id", "seq"),)

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    affidavit_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    case_id: Mapped[str] = mapped_column(String(128), nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    certifier_id: Mapped[str] = mapped_column(String(128), nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    entry_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def _compute_entry_hash(prev_hash: str, affidavit_id: str, case_id: str, artifact_sha256: str, certifier_id: str, snapshot: dict[str, Any]) -> str:
    payload = json.dumps(
        {
            "prev_hash": prev_hash,
            "affidavit_id": affidavit_id,
            "case_id": case_id,
            "artifact_sha256": artifact_sha256,
            "certifier_id": certifier_id,
            "snapshot": snapshot,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class EvidenceAffidavitLedger:
    """Thread-safe Section 63 BSA affidavit ledger with immutable snapshots & hash-chained issuance."""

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
        tables = [EvidenceAffidavitRow.__table__]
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

    def issue_affidavit(
        self,
        *,
        case_id: str,
        artifact_sha256: str,
        certifier_id: str,
        snapshot: dict[str, Any],
    ) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        affidavit_id = f"AFF-{uuid.uuid4().hex[:10].upper()}"
        snap_copy = dict(snapshot)
        with self._lock, self._open_session() as session:
            last = session.execute(
                select(EvidenceAffidavitRow).order_by(EvidenceAffidavitRow.seq.desc()).limit(1)
            ).scalar_one_or_none()
            prev_hash = last.entry_hash if last is not None else "0" * 64
            entry_hash = _compute_entry_hash(prev_hash, affidavit_id, case_id, artifact_sha256, certifier_id, snap_copy)
            session.add(
                EvidenceAffidavitRow(
                    affidavit_id=affidavit_id,
                    case_id=case_id,
                    artifact_sha256=artifact_sha256,
                    certifier_id=certifier_id,
                    snapshot=snap_copy,
                    prev_hash=prev_hash,
                    entry_hash=entry_hash,
                    issued_at=now,
                )
            )
            session.commit()
        return {
            "affidavit_id": affidavit_id,
            "case_id": case_id,
            "artifact_sha256": artifact_sha256,
            "certifier_id": certifier_id,
            "prev_hash": prev_hash,
            "entry_hash": entry_hash,
            "issued_at": now.isoformat(),
        }

    def verify_chain(self) -> dict[str, Any]:
        with self._lock, self._open_session() as session:
            rows = session.execute(select(EvidenceAffidavitRow).order_by(EvidenceAffidavitRow.seq.asc())).scalars().all()
            expected_prev = "0" * 64
            for r in rows:
                if r.prev_hash != expected_prev:
                    return {"valid": False, "broken_seq": r.seq, "count": len(rows)}
                recomputed = _compute_entry_hash(r.prev_hash, r.affidavit_id, r.case_id, r.artifact_sha256, r.certifier_id, dict(r.snapshot))
                if recomputed != r.entry_hash:
                    return {"valid": False, "broken_seq": r.seq, "count": len(rows)}
                expected_prev = r.entry_hash
            return {"valid": True, "count": len(rows), "head_hash": expected_prev}


evidence_affidavit_ledger = EvidenceAffidavitLedger()
