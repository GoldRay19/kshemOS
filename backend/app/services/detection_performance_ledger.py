"""Persistent detection performance telemetry ledger with rolling precision/recall windows & regression gates."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, String, create_engine, select
from sqlalchemy.orm import Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from app.services.persistence import Base, get_session


class DetectionMetricWindowRow(Base):
    __tablename__ = "detection_metric_windows"
    __table_args__ = (Index("ix_det_metric_model_ts", "model_version", "recorded_at"),)

    window_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)
    tp: Mapped[int] = mapped_column(Integer, nullable=False)
    fp: Mapped[int] = mapped_column(Integer, nullable=False)
    tn: Mapped[int] = mapped_column(Integer, nullable=False)
    fn: Mapped[int] = mapped_column(Integer, nullable=False)
    precision: Mapped[float] = mapped_column(Float, nullable=False)
    recall: Mapped[float] = mapped_column(Float, nullable=False)
    f1: Mapped[float] = mapped_column(Float, nullable=False)
    fpr: Mapped[float] = mapped_column(Float, nullable=False)
    regression_alert: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _compute_metrics(tp: int, fp: int, tn: int, fn: int) -> dict[str, float]:
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    fpr = fp / (fp + tn) if (fp + tn) > 0 else 0.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "fpr": round(fpr, 4),
    }


class DetectionPerformanceLedger:
    """Durable confusion-matrix telemetry ledger with F1/FPR regression gating."""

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
        tables = [DetectionMetricWindowRow.__table__]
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

    def record_window(
        self,
        *,
        model_version: str,
        tp: int,
        fp: int,
        tn: int,
        fn: int,
        min_f1: float = 0.8,
        max_fpr: float = 0.15,
        recorded_at: Optional[datetime] = None,
    ) -> dict[str, Any]:
        if min(tp, fp, tn, fn) < 0:
            raise ValueError("Confusion matrix counts must be non-negative")
        now = _ensure_utc(recorded_at or datetime.now(timezone.utc))
        metrics = _compute_metrics(tp, fp, tn, fn)
        regression = metrics["f1"] < min_f1 or metrics["fpr"] > max_fpr
        window_id = f"MET-{uuid.uuid4().hex[:10].upper()}"
        with self._lock, self._open_session() as session:
            session.add(
                DetectionMetricWindowRow(
                    window_id=window_id,
                    model_version=model_version,
                    tp=tp,
                    fp=fp,
                    tn=tn,
                    fn=fn,
                    precision=metrics["precision"],
                    recall=metrics["recall"],
                    f1=metrics["f1"],
                    fpr=metrics["fpr"],
                    regression_alert=regression,
                    recorded_at=now,
                )
            )
            session.commit()
        return {
            "window_id": window_id,
            "model_version": model_version,
            **metrics,
            "regression_alert": regression,
            "recorded_at": now.isoformat(),
        }

    def list_windows(self, model_version: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock, self._open_session() as session:
            stmt = select(DetectionMetricWindowRow).order_by(DetectionMetricWindowRow.recorded_at.desc()).limit(max(1, min(limit, 500)))
            if model_version is not None:
                stmt = stmt.where(DetectionMetricWindowRow.model_version == model_version)
            rows = session.execute(stmt).scalars().all()
            return [
                {
                    "window_id": r.window_id,
                    "model_version": r.model_version,
                    "tp": r.tp,
                    "fp": r.fp,
                    "tn": r.tn,
                    "fn": r.fn,
                    "precision": r.precision,
                    "recall": r.recall,
                    "f1": r.f1,
                    "fpr": r.fpr,
                    "regression_alert": bool(r.regression_alert),
                    "recorded_at": _ensure_utc(r.recorded_at).isoformat(),
                }
                for r in rows
            ]


detection_performance_ledger = DetectionPerformanceLedger()
