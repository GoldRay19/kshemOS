from fastapi import APIRouter, HTTPException



from app.models import (

    Incident,

    IncidentCreateRequest,

    IncidentFeedResponse,

    IncidentUpdateRequest,

    RegionStaffing,

    StaffingUpdateRequest,

    SyncBatchRequest,

    SyncBatchResponse,

)

from app.services import incidents



router = APIRouter(prefix="/api/incidents", tags=["Operational Incident Dashboard"])





@router.get("", response_model=IncidentFeedResponse)

def feed():

    return incidents.get_feed()





@router.post("", response_model=Incident, status_code=201)

def create(payload: IncidentCreateRequest):

    return incidents.create_incident(**payload.model_dump())





@router.patch("/{incident_id}", response_model=Incident)

def update(incident_id: str, payload: IncidentUpdateRequest):

    # Only fields the client actually sent are applied, so `null` is never

    # mistaken for "clear this field" — clients send "" to clear instead.

    changes = payload.model_dump(exclude_unset=True, exclude_none=True)

    expected_version = payload.expected_version

    force = payload.force or False

    result = incidents.update_incident(

        incident_id,

        changes,

        expected_version=expected_version,

        force=force,

    )

    if result is None:

        raise HTTPException(status_code=404, detail="Incident not found")

    if isinstance(result, dict) and result.get("conflict"):

        raise HTTPException(

            status_code=409,

            detail={

                "message": "Conflict detected: incident was modified on server",

                "conflict": True,

                "server_incident": result["server_incident"],

                "expected_version": result["expected_version"],

                "current_version": result["current_version"],

                "conflicting_fields": result["conflicting_fields"],

            },

        )

    return result





@router.post("/sync", response_model=SyncBatchResponse)

def sync_batch(payload: SyncBatchRequest):

    """Mobile offline sync endpoint for field units.



    Applies queued status updates, incident logs, and new reports created while

    offline. Evaluates concurrency versions to detect conflicts with HQ updates.

    """

    return incidents.sync_queue_items([item.model_dump() for item in payload.items])





@router.put("/staffing/{region}", response_model=RegionStaffing)

def update_staffing(region: str, payload: StaffingUpdateRequest):

    if not incidents.set_staffing(region, payload.officers_on_duty):

        raise HTTPException(status_code=404, detail="Unknown region")

    return {"region": region, "officers_on_duty": payload.officers_on_duty}



# ---------- Incident Resolution Quality Review API ----------

import json as _review_json
import os as _review_os
import secrets as _review_secrets

from fastapi import Depends as _ReviewDepends
from fastapi import HTTPException as _ReviewHTTPException
from fastapi import status as _ReviewStatus
from fastapi.security import HTTPAuthorizationCredentials as _ReviewCredentials
from fastapi.security import HTTPBearer as _ReviewHTTPBearer

from app.models import ResolutionReviewRequest
from app.services import audit as incident_review_audit

_incident_reviewer_bearer = _ReviewHTTPBearer(auto_error=False)


def require_incident_reviewer(
    credentials: _ReviewCredentials | None = _ReviewDepends(_incident_reviewer_bearer),
) -> str:
    if credentials is None:
        raise _ReviewHTTPException(
            status_code=_ReviewStatus.HTTP_401_UNAUTHORIZED,
            detail="Reviewer authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    raw_mapping = _review_os.getenv("INCIDENT_REVIEWER_TOKENS", "")

    try:
        configured_tokens = _review_json.loads(raw_mapping)
    except (ValueError, TypeError):
        configured_tokens = None

    if not isinstance(configured_tokens, dict):
        raise _ReviewHTTPException(
            status_code=_ReviewStatus.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Reviewer authentication is not configured",
        )

    supplied_token = credentials.credentials
    matched_reviewer = None

    for token, reviewer_id in configured_tokens.items():
        if (
            isinstance(token, str)
            and len(token) >= 32
            and isinstance(reviewer_id, str)
            and reviewer_id.strip()
            and _review_secrets.compare_digest(
                supplied_token.encode("utf-8"),
                token.encode("utf-8"),
            )
        ):
            matched_reviewer = reviewer_id.strip()

    if matched_reviewer is None:
        raise _ReviewHTTPException(
            status_code=_ReviewStatus.HTTP_401_UNAUTHORIZED,
            detail="Invalid reviewer credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return matched_reviewer


@router.post(
    "/{incident_id}/resolution-reviews",
    status_code=201,
)
def submit_incident_resolution_review(
    incident_id: str,
    request: ResolutionReviewRequest,
    reviewer_id: str = _ReviewDepends(require_incident_reviewer),
):
    try:
        review = incidents.submit_resolution_review(
            incident_id,
            reviewer_id=reviewer_id,
            decision=request.decision,
            documentation_rating=request.documentation_rating,
            feedback=request.feedback,
        )
    except ValueError as exc:
        raise _ReviewHTTPException(
            status_code=_ReviewStatus.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    if review is None:
        raise _ReviewHTTPException(
            status_code=_ReviewStatus.HTTP_404_NOT_FOUND,
            detail="Incident not found",
        )

    incident_review_audit.record_event(
        actor_id=reviewer_id,
        actor_role="reviewer",
        action="INCIDENT_RESOLUTION_REVIEWED",
        resource_type="incident",
        resource_id=incident_id,
        metadata={
            "review_id": review["review_id"],
            "decision": review["decision"],
            "documentation_rating": review["documentation_rating"],
        },
    )

    return review


@router.get("/resolution-reviews/incomplete")
def list_incomplete_resolution_reviews(
    reviewer_id: str = _ReviewDepends(require_incident_reviewer),
):
    return incidents.get_incomplete_resolution_reviews()


@router.get("/resolution-reviews/statistics")
def resolution_review_statistics(
    reviewer_id: str = _ReviewDepends(require_incident_reviewer),
):
    return incidents.get_resolution_review_statistics()



# ---------- Analyst Shift Handover API ----------

from fastapi import Body as _HandoverBody
from app.routers.graph import require_graph_analyst as require_handover_analyst
from app.services import audit as handover_audit


@router.post("/shift-handovers", status_code=201)
def create_analyst_shift_handover(
    payload: dict = _HandoverBody(...),
    analyst_id: str = Depends(require_handover_analyst),
):
    outgoing = str(payload.get("outgoing_analyst", "")).strip()

    if outgoing != analyst_id:
        raise HTTPException(
            status_code=403,
            detail="Only the authenticated outgoing analyst can initiate this handover",
        )

    try:
        handover = incidents.create_shift_handover(
            outgoing_analyst=outgoing,
            incoming_analyst=str(payload.get("incoming_analyst", "")),
            summary=str(payload.get("summary", "")),
            outstanding_actions=payload.get("outstanding_actions", []),
        )
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    handover_audit.record_event(
        actor_id=analyst_id,
        actor_role="analyst",
        action="ANALYST_SHIFT_HANDOVER_CREATED",
        resource_type="incident_handover",
        resource_id=handover["handover_id"],
        metadata={
            "incoming_analyst": handover["incoming_analyst"],
            "transferred_count": len(handover["transferred_incident_ids"]),
        },
    )

    return handover


@router.post("/shift-handovers/{handover_id}/acknowledge")
def acknowledge_analyst_shift_handover(
    handover_id: str,
    analyst_id: str = Depends(require_handover_analyst),
):
    try:
        handover = incidents.acknowledge_shift_handover(
            handover_id,
            analyst_id,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    if handover is None:
        raise HTTPException(status_code=404, detail="Handover not found")

    handover_audit.record_event(
        actor_id=analyst_id,
        actor_role="analyst",
        action="ANALYST_SHIFT_HANDOVER_ACKNOWLEDGED",
        resource_type="incident_handover",
        resource_id=handover_id,
    )

    return handover


@router.get("/shift-handovers")
def list_analyst_shift_handovers(
    analyst_id: str = Depends(require_handover_analyst),
):
    return incidents.get_shift_handovers(analyst_id)


from fastapi import Depends

# ---------- Analyst Collaboration Notes API (Issue #725) ----------

from app.routers.graph import require_graph_analyst as require_note_analyst
from app.services import audit as note_audit
from fastapi import Body as _NoteBody


@router.post("/{incident_id}/collaboration-notes")
def create_incident_collaboration_note(
    incident_id: str,
    payload: dict = _NoteBody(...),
    analyst_id: str = Depends(require_note_analyst),
):
    try:
        note = incidents.create_collaboration_note(
            incident_id,
            analyst_id,
            str(payload.get("content", "")),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    if note is None:
        raise HTTPException(status_code=404, detail="Incident not found")

    note_audit.record_event(
        actor_id=analyst_id,
        actor_role="analyst",
        action="INCIDENT_COLLABORATION_NOTE_CREATED",
        resource_type="incident",
        resource_id=incident_id,
        metadata={
            "note_id": note["note_id"],
            "mention_count": len(note["mentions"]),
        },
    )
    return note


@router.get("/{incident_id}/collaboration-notes")
def list_incident_collaboration_notes(
    incident_id: str,
    analyst_id: str = Depends(require_note_analyst),
):
    notes = incidents.get_collaboration_notes(incident_id)
    if notes is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return {"notes": notes}


@router.patch("/collaboration-notes/{note_id}")
def edit_incident_collaboration_note(
    note_id: str,
    payload: dict = _NoteBody(...),
    analyst_id: str = Depends(require_note_analyst),
):
    try:
        note = incidents.update_collaboration_note(
            note_id,
            analyst_id,
            str(payload.get("content", "")),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc))

    if note is None:
        raise HTTPException(status_code=404, detail="Note not found")

    note_audit.record_event(
        actor_id=analyst_id,
        actor_role="analyst",
        action="INCIDENT_COLLABORATION_NOTE_UPDATED",
        resource_type="incident",
        resource_id=note["incident_id"],
        metadata={
            "note_id": note_id,
            "version": note["version"],
        },
    )
    return note
