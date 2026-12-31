"""Durable distributed trace correlation store with bounded span retention & causal parent DAG checks."""

from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import DateTime, Float, Index, Integer, JSON, String, create_engine, delete, select
from sqlalchemy.orm import Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from app.services.persistence import Base, get_session


class CausalCycleError(ValueError):
    """Raised when a span attempts to reference itself or create a parent-child cycle."""


class TraceSpanRow(Base):
    __tablename__ = "trace_spans"
    __table_args__ = (Index("ix_trace_spans_trace_ts", "trace_id", "started_at"),)

    span_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False)
    parent_span_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    service_name: Mapped[str] = mapped_column(String(64), nullable=False)
    operation: Mapped[str] = mapped_column(String(128), nullable=False)
    duration_ms: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="OK")
    attributes: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class DistributedTracingLedger:
    """Persistent bounded span store with causal parent DAG validation and retention pruning."""

    def __init__(self, database_url: str | None = None, *, max_spans_per_trace: int = 200) -> None:
        self._lock = threading.RLock()
        self.max_spans_per_trace = max(1, max_spans_per_trace)
        self._engine = None
        self._session_factory = None
        self._schema_ready = False
        if database_url:
            connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
            self._engine = create_engine(database_url, connect_args=connect_args, future=True)
            self._session_factory = sessionmaker(bind=self._engine, autoflush=False, autocommit=False, expire_on_commit=False)
            self._ensure_schema()

    def _ensure_schema(self) -> None:
        tables = [TraceSpanRow.__table__]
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

    def record_span(
        self,
        *,
        trace_id: str,
        span_id: str,
        service_name: str,
        operation: str,
        duration_ms: float,
        parent_span_id: Optional[str] = None,
        status: str = "OK",
        attributes: Optional[dict[str, Any]] = None,
        started_at: Optional[datetime] = None,
    ) -> dict[str, Any]:
        if parent_span_id == span_id:
            raise CausalCycleError("Span cannot be its own parent")
        ts = _ensure_utc(started_at or datetime.now(timezone.utc))
        with self._lock, self._open_session() as session:
            # Verify parent chain does not form a cycle within the trace.
            if parent_span_id is not None:
                cursor = parent_span_id
                seen: set[str] = {span_id}
                while cursor is not None:
                    if cursor in seen:
                        raise CausalCycleError(f"Causal cycle detected involving span {cursor}")
                    seen.add(cursor)
                    parent_row = session.get(TraceSpanRow, cursor)
                    cursor = parent_row.parent_span_id if parent_row is not None else None

            session.add(
                TraceSpanRow(
                    span_id=span_id,
                    trace_id=trace_id,
                    parent_span_id=parent_span_id,
                    service_name=service_name,
                    operation=operation,
                    duration_ms=float(max(0.0, duration_ms)),
                    status=status,
                    attributes=dict(attributes or {}),
                    started_at=ts,
                )
            )
            session.flush()

            # Enforce bounded span retention per trace.
            existing = session.execute(
                select(TraceSpanRow)
                .where(TraceSpanRow.trace_id == trace_id)
                .order_by(TraceSpanRow.started_at.desc())
            ).scalars().all()
            if len(existing) > self.max_spans_per_trace:
                drop_ids = [r.span_id for r in existing[self.max_spans_per_trace :]]
                session.execute(delete(TraceSpanRow).where(TraceSpanRow.span_id.in_(drop_ids)))
            session.commit()
        return {
            "trace_id": trace_id,
            "span_id": span_id,
            "parent_span_id": parent_span_id,
            "service_name": service_name,
            "operation": operation,
            "duration_ms": float(max(0.0, duration_ms)),
            "status": status,
            "started_at": ts.isoformat(),
        }

    def get_trace(self, trace_id: str) -> list[dict[str, Any]]:
        with self._lock, self._open_session() as session:
            rows = session.execute(
                select(TraceSpanRow)
                .where(TraceSpanRow.trace_id == trace_id)
                .order_by(TraceSpanRow.started_at.asc())
            ).scalars().all()
            return [
                {
                    "trace_id": r.trace_id,
                    "span_id": r.span_id,
                    "parent_span_id": r.parent_span_id,
                    "service_name": r.service_name,
                    "operation": r.operation,
                    "duration_ms": r.duration_ms,
                    "status": r.status,
                    "attributes": dict(r.attributes or {}),
                    "started_at": _ensure_utc(r.started_at).isoformat(),
                }
                for r in rows
            ]


distributed_tracing_ledger = DistributedTracingLedger()
