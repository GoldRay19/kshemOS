"""Officer-only preview endpoint for sanitizing case notes."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.security import Principal, require_principal_roles
from app.services.case_notes_sanitizer import MAX_NOTE_LENGTH, sanitize_case_note

router = APIRouter(prefix="/api/case-notes", tags=["Case Notes Sanitizer"])
_require_case_note_officer = require_principal_roles(
    "officer", "responder", "supervisor", "commander", "command_officer", "admin"
)


class CaseNotePreviewRequest(BaseModel):
    note: str = Field(min_length=1, max_length=MAX_NOTE_LENGTH)


@router.post("/preview")
def preview_case_note(
    payload: CaseNotePreviewRequest,
    principal: Principal = Depends(_require_case_note_officer),
) -> dict:
    try:
        return sanitize_case_note(payload.note)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
