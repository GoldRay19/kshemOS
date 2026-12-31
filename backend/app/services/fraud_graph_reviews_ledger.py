"""Persistent fraud graph review workflow with CAS transitions, dual-signoff & immutable audit trail."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import DateTime, Index, Integer, String, UniqueConstraint, and_, create_engine, select, update
from sqlalchemy.orm import Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from app.services.persistence import Base, get_session


class ReviewConflictError(ValueError):
    """Raised on stale CAS version during review transition."""


class SelfSignoffForbiddenError(PermissionError):
    """Raised when the reviewer attempts to self-signoff closure."""


class FraudGraphReviewRow(Base):
    __tablename__ = "fraud_graph_review_ledger"
    __table_args__ = (Index("ix_fg_review_case_status", "case_id", "status"),)

    review_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(128), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(256), nullable=False)
    risk_tier: Mapped[str] = mapped_column(String(24), nullable=False, default="high")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    opened_by: Mapped[str] = mapped_column(String(128), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class FraudGraphReviewSignoffRow(Base):
    __tablename__ = "fraud_graph_review_signoffs"
    __table_args__ = (UniqueConstraint("review_id", "signer_id", name="uq_fg_review_signer"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    review_id: Mapped[str] = mapped_column(String(64), nullable=False)
    signer_id: Mapped[str] = mapped_column(String(128), nullable=False)
    signed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class FraudGraphReviewAuditRow(Base):
    __tablename__ = "fraud_graph_review_audit"
    __table_args__ = (Index("ix_fg_review_audit_rev", "review_id", "id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    review_id: Mapped[str] = mapped_column(String(64), nullable=False)
    from_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    note: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class FraudGraphReviewsLedger:
    """Durable CAS-guarded analyst review workflow requiring dual signoff for high-risk closures."""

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
        tables = [FraudGraphReviewRow.__table__, FraudGraphReviewSignoffRow.__table__, FraudGraphReviewAuditRow.__table__]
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

    def open_review(self, *, case_id: str, entity_id: str, actor_id: str, risk_tier: str = "high") -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        review_id = f"REV-{uuid.uuid4().hex[:10].upper()}"
        with self._lock, self._open_session() as session:
            session.add(
                FraudGraphReviewRow(
                    review_id=review_id,
                    case_id=case_id,
                    entity_id=entity_id,
                    risk_tier=risk_tier,
                    status="OPEN",
                    opened_by=actor_id,
                    version=1,
                    updated_at=now,
                )
            )
            session.add(FraudGraphReviewAuditRow(review_id=review_id, from_status=None, to_status="OPEN", actor_id=actor_id, created_at=now))
            session.commit()
        return {"review_id": review_id, "status": "OPEN", "version": 1}

    def escalate(self, *, review_id: str, actor_id: str, expected_version: int, note: str = "") -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        with self._lock, self._open_session() as session:
            row = session.get(FraudGraphReviewRow, review_id)
            if row is None:
                raise KeyError(f"Unknown review_id: {review_id}")
            next_ver = expected_version + 1
            res = session.execute(
                update(FraudGraphReviewRow)
                .where(and_(FraudGraphReviewRow.review_id == review_id, FraudGraphReviewRow.version == expected_version))
                .values(status="ESCALATED", version=next_ver, updated_at=now)
            )
            if (res.rowcount or 0) != 1:
                raise ReviewConflictError(f"Stale version {expected_version}")
            session.add(FraudGraphReviewAuditRow(review_id=review_id, from_status="OPEN", to_status="ESCALATED", actor_id=actor_id, note=note[:256], created_at=now))
            session.commit()
            return {"review_id": review_id, "status": "ESCALATED", "version": next_ver}

    def signoff_close(self, *, review_id: str, signer_id: str) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        with self._lock, self._open_session() as session:
            row = session.get(FraudGraphReviewRow, review_id)
            if row is None:
                raise KeyError(f"Unknown review_id: {review_id}")
            if signer_id == row.opened_by:
                raise SelfSignoffForbiddenError("Review opener cannot self-signoff closure")
            existing = session.execute(
                select(FraudGraphReviewSignoffRow).where(
                    and_(FraudGraphReviewSignoffRow.review_id == review_id, FraudGraphReviewSignoffRow.signer_id == signer_id)
                )
            ).scalar_one_or_none()
            if existing is None:
                session.add(FraudGraphReviewSignoffRow(review_id=review_id, signer_id=signer_id, signed_at=now))
                session.flush()
                session.add(FraudGraphReviewAuditRow(review_id=review_id, from_status=row.status, to_status="SIGNOFF", actor_id=signer_id, created_at=now))
            required = 2 if row.risk_tier == "high" else 1
            signoffs = session.execute(
                select(FraudGraphReviewSignoffRow).where(FraudGraphReviewSignoffRow.review_id == review_id)
            ).scalars().all()
            if len(signoffs) >= required:
                row.status = "CLOSED"
                row.version += 1
                row.updated_at = now
                session.add(FraudGraphReviewAuditRow(review_id=review_id, from_status="ESCALATED", to_status="CLOSED", actor_id=signer_id, created_at=now))
            session.commit()
            return {"review_id": review_id, "status": row.status, "signoffs": len(signoffs), "required": required}

    def list_audit(self, review_id: str) -> list[dict[str, Any]]:
        with self._lock, self._open_session() as session:
            rows = session.execute(
                select(FraudGraphReviewAuditRow)
                .where(FraudGraphReviewAuditRow.review_id == review_id)
                .order_by(FraudGraphReviewAuditRow.id.asc())
            ).scalars().all()
            return [{"from_status": r.from_status, "to_status": r.to_status, "actor_id": r.actor_id, "note": r.note} for r in rows]


fraud_graph_reviews_ledger = FraudGraphReviewsLedger()
