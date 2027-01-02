"""System-wide health diagnostics."""
from __future__ import annotations

import time
import os
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text

from app.services.persistence import get_session


class SystemHealthService:
    def __init__(self) -> None:
        self.failures: list[dict[str, Any]] = []

    def _check_database(self) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            with get_session() as session:
                session.execute(text("SELECT 1"))
            return {
                "status": "healthy",
                "latency_ms": round((time.perf_counter() - started) * 1000, 2),
            }
        except Exception:
            self._record_failure("database")
            return {"status": "unhealthy"}

    def _check_secret_rotation(self) -> dict[str, Any]:
        """Validate authentication secret configuration without exposing values."""
        names = ("KSHEMOS_API_TOKENS", "KSHEMOS_ACCESS_TOKENS")
        configured = []

        for name in names:
            value = os.getenv(name, "").strip()
            if not value:
                continue

            if name == "KSHEMOS_API_TOKENS":
                try:
                    parsed = json.loads(value)
                    if not isinstance(parsed, dict) or not parsed:
                        raise ValueError("Expected a non-empty object")
                except (ValueError, TypeError):
                    return {
                        "status": "unhealthy",
                        "reason": "invalid_configuration",
                        "secret": name,
                    }

            configured.append(name)

        if not configured:
            return {
                "status": "unhealthy",
                "reason": "missing_required_configuration",
            }

        expired = []
        now = time.time()

        for name in configured:
            expiry = os.getenv(f"{name}_EXPIRES_AT", "").strip()
            if expiry:
                try:
                    if float(expiry) <= now:
                        expired.append(name)
                except ValueError:
                    return {
                        "status": "unhealthy",
                        "reason": "invalid_expiration_metadata",
                        "secret": name,
                    }

        if expired:
            return {
                "status": "unhealthy",
                "reason": "expired_secret",
                "secrets": expired,
            }

        return {
            "status": "healthy",
            "configured": configured,
            "rotation_ready": True,
        }

    def _record_failure(self, component: str) -> None:
        self.failures.append({
            "component": component,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        self.failures = self.failures[-100:]

    def diagnostics(self) -> dict[str, Any]:
        database = self._check_database()
        secrets = self._check_secret_rotation()
        healthy = (
            database["status"] == "healthy"
            and secrets["status"] == "healthy"
        )
        return {
            "status": "healthy" if healthy else "unhealthy",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "components": {
                "database": database,
                "secret_rotation": secrets,
            },
            "recent_failures": list(self.failures),
        }

    def liveness(self) -> dict[str, str]:
        return {"status": "alive"}

    def readiness(self) -> dict[str, Any]:
        result = self.diagnostics()
        return {
            "status": result["status"],
            "components": result["components"],
            "timestamp": result["timestamp"],
        }


system_health_service = SystemHealthService()
