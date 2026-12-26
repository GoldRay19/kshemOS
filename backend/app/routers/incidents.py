import json
import os
import secrets

from fastapi import APIRouter, HTTPException, Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer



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





bearer_scheme = HTTPBearer(auto_error=False)


def require_escalation_approver(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> str:
    """Resolve approver identity from server-configured bearer credentials."""
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="Escalation approver authentication is required",
        )

    configured = os.getenv("INCIDENT_ESCALATION_APPROVER_TOKENS", "")
    if not configured:
        raise HTTPException(
            status_code=503,
            detail="Escalation approver authentication is not configured",
        )

    try:
        token_map = json.loads(configured)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=503,
            detail="Invalid approver token configuration",
        ) from exc

    if not isinstance(token_map, dict):
        raise HTTPException(status_code=503, detail="Invalid approver token mapping")

    for token, approver_id in token_map.items():
        if (
            isinstance(token, str)
            and len(token) >= 32
            and isinstance(approver_id, str)
            and approver_id.strip()
            and secrets.compare_digest(
                credentials.credentials.encode(),
                token.encode(),
            )
        ):
            return approver_id.strip()

    raise HTTPException(status_code=401, detail="Invalid approver credentials")


@router.post("/{incident_id}/escalation-approvals", status_code=201)
def request_escalation_approval(incident_id: str, payload: dict):
    try:
        result = incidents.create_escalation_approval(
            incident_id,
            str(payload.get("reason", "")),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    if result is None:
        raise HTTPException(status_code=404, detail="Incident not found")

    return result


@router.post("/escalation-approvals/{request_id}/decision")
def decide_escalation(
    request_id: str,
    payload: dict,
    approver_id: str = Depends(require_escalation_approver),
):
    try:
        result = incidents.decide_escalation_approval(
            request_id,
            approver_id=approver_id,
            decision=str(payload.get("decision", "")),
            reason=str(payload.get("reason", "")),
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    if result is None:
        raise HTTPException(status_code=404, detail="Approval request not found")

    return result


@router.get("/escalation-approvals/{request_id}")
def escalation_approval_status(request_id: str):
    result = incidents.get_escalation_approval(request_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Approval request not found")
    return result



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

