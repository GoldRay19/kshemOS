"""Durable advisory subscription registry with idempotent topic preferences & bounce suppression."""

from __future__ import annotations

import threading
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Boolean, DateTime, Index, Integer, String, UniqueConstraint, and_, create_engine, select
from sqlalchemy.orm import Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from app.services.persistence import Base, get_session


class AdvisorySubscriptionRow(Base):
    __tablename__ = "advisory_subscriptions_ledger"
    __table_args__ = (
        UniqueConstraint("tenant_id", "subscriber_id", "topic", name="uq_adv_sub_tenant_topic"),
        Index("ix_adv_sub_active", "tenant_id", "topic", "active", "suppressed"),
    )

    subscription_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)
    subscriber_id: Mapped[str] = mapped_column(String(128), nullable=False)
    topic: Mapped[str] = mapped_column(String(64), nullable=False)
    channel: Mapped[str] = mapped_column(String(24), nullable=False, default="push")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    bounce_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    suppressed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AdvisorySubscriptionsLedger:
    """Tenant-scoped idempotent subscription registry with automated bounce suppression."""

    def __init__(self, database_url: str | None = None, *, bounce_threshold: int = 3) -> None:
        self._lock = threading.RLock()
        self.bounce_threshold = max(1, bounce_threshold)
        self._engine = None
        self._session_factory = None
        self._schema_ready = False
        if database_url:
            connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
            self._engine = create_engine(database_url, connect_args=connect_args, future=True)
            self._session_factory = sessionmaker(bind=self._engine, autoflush=False, autocommit=False, expire_on_commit=False)
            self._ensure_schema()

    def _ensure_schema(self) -> None:
        tables = [AdvisorySubscriptionRow.__table__]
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

    def subscribe(self, *, tenant_id: str, subscriber_id: str, topic: str, channel: str = "push") -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        with self._lock, self._open_session() as session:
            row = session.execute(
                select(AdvisorySubscriptionRow).where(
                    and_(
                        AdvisorySubscriptionRow.tenant_id == tenant_id,
                        AdvisorySubscriptionRow.subscriber_id == subscriber_id,
                        AdvisorySubscriptionRow.topic == topic,
                    )
                )
            ).scalar_one_or_none()
            if row is None:
                row = AdvisorySubscriptionRow(
                    subscription_id=f"SUB-{uuid.uuid4().hex[:10].upper()}",
                    tenant_id=tenant_id,
                    subscriber_id=subscriber_id,
                    topic=topic,
                    channel=channel,
                    active=True,
                    bounce_count=0,
                    suppressed=False,
                    updated_at=now,
                )
                session.add(row)
            else:
                row.channel = channel
                row.active = True
                row.updated_at = now
            session.commit()
            return {
                "subscription_id": row.subscription_id,
                "active": bool(row.active),
                "suppressed": bool(row.suppressed),
                "bounce_count": row.bounce_count,
            }

    def unsubscribe(self, *, tenant_id: str, subscriber_id: str, topic: str) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        with self._lock, self._open_session() as session:
            row = session.execute(
                select(AdvisorySubscriptionRow).where(
                    and_(
                        AdvisorySubscriptionRow.tenant_id == tenant_id,
                        AdvisorySubscriptionRow.subscriber_id == subscriber_id,
                        AdvisorySubscriptionRow.topic == topic,
                    )
                )
            ).scalar_one_or_none()
            if row is None:
                raise KeyError("Subscription not found")
            row.active = False
            row.updated_at = now
            session.commit()
            return {"subscription_id": row.subscription_id, "active": False}

    def record_bounce(self, *, subscription_id: str) -> dict[str, Any]:
        now = datetime.now(timezone.utc)
        with self._lock, self._open_session() as session:
            row = session.get(AdvisorySubscriptionRow, subscription_id)
            if row is None:
                raise KeyError("Subscription not found")
            row.bounce_count += 1
            if row.bounce_count >= self.bounce_threshold:
                row.suppressed = True
            row.updated_at = now
            session.commit()
            return {"subscription_id": row.subscription_id, "bounce_count": row.bounce_count, "suppressed": bool(row.suppressed)}

    def list_deliverable(self, *, tenant_id: str, topic: str) -> list[dict[str, Any]]:
        with self._lock, self._open_session() as session:
            rows = session.execute(
                select(AdvisorySubscriptionRow).where(
                    and_(
                        AdvisorySubscriptionRow.tenant_id == tenant_id,
                        AdvisorySubscriptionRow.topic == topic,
                        AdvisorySubscriptionRow.active.is_(True),
                        AdvisorySubscriptionRow.suppressed.is_(False),
                    )
                )
            ).scalars().all()
            return [
                {"subscription_id": r.subscription_id, "subscriber_id": r.subscriber_id, "channel": r.channel}
                for r in rows
            ]


advisory_subscriptions_ledger = AdvisorySubscriptionsLedger()
