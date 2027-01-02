"""Database-backed checkpoints for resumable event replay."""

from __future__ import annotations

import time
import uuid
from typing import Any

from sqlalchemy import select

from app.services.persistence import EventReplayCheckpointRecord, get_session


def create_checkpoint(
    event_refs: list[str],
    batch_size: int = 100,
    schema_version: str | None = None,
) -> dict[str, Any]:
    if batch_size < 1:
        raise ValueError("batch_size must be positive")

    now = int(time.time() * 1000)
    replay_id = uuid.uuid4().hex

    with get_session() as session:
        record = EventReplayCheckpointRecord(
            replay_id=replay_id,
            event_refs=list(event_refs),
            next_offset=0,
            batch_size=batch_size,
            attempts=0,
            status="pending",
            schema_version=schema_version,
            report={},
            created_at=now,
            updated_at=now,
        )
        session.add(record)
        session.commit()

    return get_checkpoint(replay_id)


def get_checkpoint(replay_id: str) -> dict[str, Any]:
    with get_session() as session:
        record = session.get(EventReplayCheckpointRecord, replay_id)
        if record is None:
            raise KeyError(f"Replay checkpoint not found: {replay_id}")

        return {
            "replay_id": record.replay_id,
            "event_refs": list(record.event_refs),
            "next_offset": record.next_offset,
            "batch_size": record.batch_size,
            "attempts": record.attempts,
            "status": record.status,
            "schema_version": record.schema_version,
            "report": dict(record.report or {}),
            "created_at": record.created_at,
            "updated_at": record.updated_at,
        }


def advance_checkpoint(
    replay_id: str,
    processed_count: int,
    report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if processed_count < 0:
        raise ValueError("processed_count cannot be negative")

    now = int(time.time() * 1000)

    with get_session() as session:
        record = session.execute(
            select(EventReplayCheckpointRecord)
            .where(EventReplayCheckpointRecord.replay_id == replay_id)
            .with_for_update()
        ).scalar_one_or_none()

        if record is None:
            raise KeyError(f"Replay checkpoint not found: {replay_id}")

        record.next_offset = min(
            len(record.event_refs),
            record.next_offset + processed_count,
        )
        record.attempts += 1
        record.status = (
            "completed"
            if record.next_offset >= len(record.event_refs)
            else "pending"
        )
        if report:
            record.report = {**(record.report or {}), **report}
        record.updated_at = now
        session.commit()

    return get_checkpoint(replay_id)


def get_pending_checkpoints(limit: int = 100) -> list[dict[str, Any]]:
    if limit < 1:
        raise ValueError("limit must be positive")

    with get_session() as session:
        records = session.execute(
            select(EventReplayCheckpointRecord)
            .where(EventReplayCheckpointRecord.status == "pending")
            .order_by(EventReplayCheckpointRecord.created_at.asc())
            .limit(limit)
        ).scalars().all()

        return [
            {
                "replay_id": record.replay_id,
                "next_offset": record.next_offset,
                "batch_size": record.batch_size,
                "remaining": len(record.event_refs) - record.next_offset,
                "status": record.status,
            }
            for record in records
        ]
