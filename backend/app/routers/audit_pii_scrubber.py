"""Authenticated endpoint to validate and preview scrubbed audit events."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.security import Principal, require_principal_roles
from app.services.audit_pii_scrubber import validate_audit_event

router = APIRouter(prefix="/api/audit-pii", tags=["Audit PII Scrubber"])
_require_audit_writer = require_principal_roles(
    "officer", "responder", "supervisor", "commander", "command_officer", "admin"
)


class AuditEventPreviewRequest(BaseModel):
    action: str = Field(min_length=1, max_length=100)
    resource_type: str = Field(min_length=1, max_length=100)
    outcome: str = "success"
    metadata: dict[str, Any] = Field(default_factory=dict)


@router.post("/preview")
def preview_audit_event(
    payload: AuditEventPreviewRequest,
    principal: Principal = Depends(_require_audit_writer),
) -> dict:
    try:
        return {"event": validate_audit_event(payload.model_dump())}
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
