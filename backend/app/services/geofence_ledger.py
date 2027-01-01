"""Durable jurisdiction geofence registry with versioned GeoJSON polygons & boundary audit trail."""

from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import DateTime, Integer, JSON, String, UniqueConstraint, and_, create_engine, select
from sqlalchemy.orm import Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from app.services.persistence import Base, get_session


class GeofenceValidationError(ValueError):
    """Raised when a GeoJSON polygon fails coordinate or vertex-bound validation."""


class GeofenceVersionRow(Base):
    __tablename__ = "geofence_versions"
    __table_args__ = (UniqueConstraint("geofence_id", "version", name="uq_geofence_ver"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    geofence_id: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    jurisdiction: Mapped[str] = mapped_column(String(64), nullable=False)
    polygon_geojson: Mapped[dict] = mapped_column(JSON, nullable=False)
    digest_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_by: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


def _validate_polygon(polygon: dict[str, Any]) -> None:
    if not isinstance(polygon, dict) or polygon.get("type") != "Polygon":
        raise GeofenceValidationError("GeoJSON geometry type must be 'Polygon'")
    coords = polygon.get("coordinates")
    if not isinstance(coords, list) or not coords or not isinstance(coords[0], list):
        raise GeofenceValidationError("Polygon coordinates outer ring is required")
    ring = coords[0]
    distinct = len(ring) - 1 if len(ring) >= 4 and ring[0] == ring[-1] else len(ring)
    if distinct < 3 or distinct > 500:
        raise GeofenceValidationError(f"Polygon must have 3..500 distinct vertices (got {distinct})")
    for pt in ring:
        if not isinstance(pt, (list, tuple)) or len(pt) < 2:
            raise GeofenceValidationError("Invalid coordinate element")
        lng, lat = float(pt[0]), float(pt[1])
        if not (-180.0 <= lng <= 180.0 and -90.0 <= lat <= 90.0):
            raise GeofenceValidationError(f"Coordinate out of bounds: [{lng}, {lat}]")


def _polygon_digest(geofence_id: str, version: int, jurisdiction: str, polygon: dict[str, Any]) -> str:
    raw = json.dumps(
        {"geofence_id": geofence_id, "version": version, "jurisdiction": jurisdiction, "polygon": polygon},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class GeofenceLedger:
    """Durable, version-pinned GeoJSON jurisdiction geofence registry."""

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
        tables = [GeofenceVersionRow.__table__]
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

    def publish_geofence(
        self,
        *,
        geofence_id: str,
        jurisdiction: str,
        polygon_geojson: dict[str, Any],
        actor_id: str = "system",
    ) -> dict[str, Any]:
        _validate_polygon(polygon_geojson)
        now = datetime.now(timezone.utc)
        with self._lock, self._open_session() as session:
            latest = session.execute(
                select(GeofenceVersionRow)
                .where(GeofenceVersionRow.geofence_id == geofence_id)
                .order_by(GeofenceVersionRow.version.desc())
                .limit(1)
            ).scalar_one_or_none()
            version = (latest.version + 1) if latest else 1
            digest = _polygon_digest(geofence_id, version, jurisdiction, polygon_geojson)
            session.add(
                GeofenceVersionRow(
                    geofence_id=geofence_id,
                    version=version,
                    jurisdiction=jurisdiction,
                    polygon_geojson=polygon_geojson,
                    digest_sha256=digest,
                    updated_by=actor_id,
                    created_at=now,
                )
            )
            session.commit()
        return {"geofence_id": geofence_id, "version": version, "jurisdiction": jurisdiction, "digest_sha256": digest}

    def list_history(self, geofence_id: str) -> list[dict[str, Any]]:
        with self._lock, self._open_session() as session:
            rows = session.execute(
                select(GeofenceVersionRow)
                .where(GeofenceVersionRow.geofence_id == geofence_id)
                .order_by(GeofenceVersionRow.version.asc())
            ).scalars().all()
            return [
                {
                    "geofence_id": r.geofence_id,
                    "version": r.version,
                    "jurisdiction": r.jurisdiction,
                    "digest_sha256": r.digest_sha256,
                    "updated_by": r.updated_by,
                }
                for r in rows
            ]


geofence_ledger = GeofenceLedger()
