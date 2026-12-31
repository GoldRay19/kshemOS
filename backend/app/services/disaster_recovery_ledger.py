"""Persistent disaster recovery runbook ledger with verified backup checksums, RTO/RPO SLA & drill receipts."""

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


class BackupIntegrityError(ValueError):
    """Raised when a backup snapshot fails SHA-256 manifest verification."""


class DRBackupSnapshotRow(Base):
    __tablename__ = "dr_backup_snapshots"
    __table_args__ = (Index("ix_dr_backup_region_ts", "region", "created_at"),)

    snapshot_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    region: Mapped[str] = mapped_column(String(64), nullable=False)
    manifest_json: Mapped[str] = mapped_column(String(2048), nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    rpo_minutes: Mapped[float] = mapped_column(Float, nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False, default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class DRRestoreReceiptRow(Base):
    __tablename__ = "dr_restore_receipts"
    __table_args__ = (Index("ix_dr_restore_snap", "snapshot_id", "executed_at"),)

    receipt_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    snapshot_id: Mapped[str] = mapped_column(String(64), nullable=False)
    rto_minutes: Mapped[float] = mapped_column(Float, nullable=False)
    rpo_minutes: Mapped[float] = mapped_column(Float, nullable=False)
    sla_met: Mapped[bool] = mapped_column(Boolean, nullable=False)
    receipt_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    executed_by: Mapped[str] = mapped_column(String(128), nullable=False)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class DisasterRecoveryLedger:
    """Durable backup manifest verification, RTO/RPO SLA evaluation & immutable restore receipts."""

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
        tables = [DRBackupSnapshotRow.__table__, DRRestoreReceiptRow.__table__]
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

    def register_backup(
        self,
        *,
        region: str,
        manifest: dict[str, Any],
        size_bytes: int,
        rpo_minutes: float,
        created_by: str = "system",
        created_at: Optional[datetime] = None,
    ) -> dict[str, Any]:
        if size_bytes < 0 or rpo_minutes < 0:
            raise ValueError("size_bytes and rpo_minutes must be non-negative")
        now = _ensure_utc(created_at or datetime.now(timezone.utc))
        canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":"))
        checksum = _sha256_text(canonical)
        snapshot_id = f"SNAP-{uuid.uuid4().hex[:10].upper()}"
        with self._lock, self._open_session() as session:
            session.add(
                DRBackupSnapshotRow(
                    snapshot_id=snapshot_id,
                    region=region,
                    manifest_json=canonical,
                    checksum_sha256=checksum,
                    size_bytes=size_bytes,
                    rpo_minutes=float(rpo_minutes),
                    verified=True,
                    created_by=created_by,
                    created_at=now,
                )
            )
            session.commit()
        return {
            "snapshot_id": snapshot_id,
            "region": region,
            "checksum_sha256": checksum,
            "size_bytes": size_bytes,
            "rpo_minutes": float(rpo_minutes),
            "created_at": now.isoformat(),
        }

    def verify_backup(self, snapshot_id: str) -> dict[str, Any]:
        with self._lock, self._open_session() as session:
            row = session.get(DRBackupSnapshotRow, snapshot_id)
            if row is None:
                raise KeyError(f"Unknown snapshot_id: {snapshot_id}")
            computed = _sha256_text(row.manifest_json)
            ok = computed == row.checksum_sha256
            return {
                "snapshot_id": snapshot_id,
                "stored_checksum": row.checksum_sha256,
                "computed_checksum": computed,
                "verified": ok,
            }

    def record_restore_drill(
        self,
        *,
        snapshot_id: str,
        rto_minutes: float,
        target_rto_minutes: float = 30.0,
        target_rpo_minutes: float = 15.0,
        executed_by: str = "system",
        executed_at: Optional[datetime] = None,
    ) -> dict[str, Any]:
        now = _ensure_utc(executed_at or datetime.now(timezone.utc))
        with self._lock, self._open_session() as session:
            snap = session.get(DRBackupSnapshotRow, snapshot_id)
            if snap is None:
                raise KeyError(f"Unknown snapshot_id: {snapshot_id}")
            if _sha256_text(snap.manifest_json) != snap.checksum_sha256:
                raise BackupIntegrityError(f"Backup {snapshot_id} failed SHA-256 verification")
            sla_met = (rto_minutes <= target_rto_minutes) and (snap.rpo_minutes <= target_rpo_minutes)
            receipt_id = f"RST-{uuid.uuid4().hex[:10].upper()}"
            receipt_digest = _sha256_text(
                f"{receipt_id}|{snapshot_id}|{rto_minutes:.2f}|{snap.rpo_minutes:.2f}|{sla_met}|{executed_by}|{now.isoformat()}"
            )
            session.add(
                DRRestoreReceiptRow(
                    receipt_id=receipt_id,
                    snapshot_id=snapshot_id,
                    rto_minutes=float(rto_minutes),
                    rpo_minutes=float(snap.rpo_minutes),
                    sla_met=sla_met,
                    receipt_sha256=receipt_digest,
                    executed_by=executed_by,
                    executed_at=now,
                )
            )
            session.commit()
        return {
            "receipt_id": receipt_id,
            "snapshot_id": snapshot_id,
            "rto_minutes": float(rto_minutes),
            "rpo_minutes": float(snap.rpo_minutes),
            "sla_met": sla_met,
            "receipt_sha256": receipt_digest,
            "executed_by": executed_by,
            "executed_at": now.isoformat(),
        }

    def list_restore_receipts(self, snapshot_id: str | None = None) -> list[dict[str, Any]]:
        with self._lock, self._open_session() as session:
            stmt = select(DRRestoreReceiptRow).order_by(DRRestoreReceiptRow.executed_at.asc())
            if snapshot_id is not None:
                stmt = stmt.where(DRRestoreReceiptRow.snapshot_id == snapshot_id)
            rows = session.execute(stmt).scalars().all()
            return [
                {
                    "receipt_id": r.receipt_id,
                    "snapshot_id": r.snapshot_id,
                    "rto_minutes": r.rto_minutes,
                    "rpo_minutes": r.rpo_minutes,
                    "sla_met": bool(r.sla_met),
                    "receipt_sha256": r.receipt_sha256,
                    "executed_by": r.executed_by,
                    "executed_at": _ensure_utc(r.executed_at).isoformat(),
                }
                for r in rows
            ]


disaster_recovery_ledger = DisasterRecoveryLedger()
