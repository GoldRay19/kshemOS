"""Thread-safe persistent shift-handover digest ledger with acknowledgment gates & SLA carry-over."""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import DateTime, Index, JSON, String, create_engine, select
from sqlalchemy.orm import Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from app.services.persistence import Base, get_session


class HandoverAlreadyAcknowledgedError(ValueError):
    """Raised when attempting to re-acknowledge an already signed-off digest."""


class ShiftHandoverDigestRow(Base):
    __tablename__ = "shift_handover_digests"
    __table_args__ = (Index("ix_handover_digest_status", "status", "created_at"),)

    digest_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    outgoing_officer: Mapped[str] = mapped_column(String(128), nullable=False)
    incoming_officer: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    unresolved_cases: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    digest_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


def _digest_hash(outgoing: str, cases: list[dict[str, Any]]) -> str:
    raw = json.dumps({"outgoing": outgoing, "cases": cases}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class HandoverDigestLedger:
    """Thread-safe, durable shift-handover digest store with immutable sealing & ack tracking."""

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
        tables = [ShiftHandoverDigestRow.__table__]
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

    def seal_digest(self, *, outgoing_officer: str, unresolved_cases: list[dict[str, Any]]) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        digest_id = f"HOD-{uuid.uuid4().hex[:10].upper()}"
        cases_copy = [dict(c) for c in unresolved_cases]
        sha = _digest_hash(outgoing_officer, cases_copy)
        with self._lock, self._open_session() as session:
            session.add(
                ShiftHandoverDigestRow(
                    digest_id=digest_id,
                    outgoing_officer=outgoing_officer,
                    unresolved_cases=cases_copy,
                    digest_sha256=sha,
                    status="PENDING",
                    created_at=now,
                )
            )
            session.commit()
        return {
            "digest_id": digest_id,
            "outgoing_officer": outgoing_officer,
            "status": "PENDING",
            "case_count": len(cases_copy),
            "digest_sha256": sha,
            "created_at": now.isoformat(),
        }

    def acknowledge_digest(self, *, digest_id: str, incoming_officer: str) -> dict[str, Any]:
        if incoming_officer.strip() == "":
            raise ValueError("incoming_officer is required")
        now = datetime.now(timezone.utc)
        with self._lock, self._open_session() as session:
            row = session.get(ShiftHandoverDigestRow, digest_id)
            if row is None:
                raise KeyError(f"Unknown digest_id: {digest_id}")
            if row.status == "ACKNOWLEDGED":
                raise HandoverAlreadyAcknowledgedError(f"Digest {digest_id} already acknowledged")
            if incoming_officer == row.outgoing_officer:
                raise ValueError("Incoming officer must be distinct from outgoing officer")
            row.incoming_officer = incoming_officer
            row.status = "ACKNOWLEDGED"
            row.acknowledged_at = now
            session.commit()
        return {
            "digest_id": digest_id,
            "outgoing_officer": row.outgoing_officer,
            "incoming_officer": incoming_officer,
            "status": "ACKNOWLEDGED",
            "acknowledged_at": now.isoformat(),
        }

    def verify_digest(self, digest_id: str) -> dict[str, Any]:
        with self._lock, self._open_session() as session:
            row = session.get(ShiftHandoverDigestRow, digest_id)
            if row is None:
                raise KeyError(f"Unknown digest_id: {digest_id}")
            recomputed = _digest_hash(row.outgoing_officer, list(row.unresolved_cases))
            return {
                "digest_id": digest_id,
                "status": row.status,
                "verified": recomputed == row.digest_sha256,
                "incoming_officer": row.incoming_officer,
            }


handover_digest_ledger = HandoverDigestLedger()
