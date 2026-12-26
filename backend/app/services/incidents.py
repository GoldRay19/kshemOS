"""

Incident lifecycle for the Operational Incident Dashboard.



Every citizen report becomes an incident. Severity starts from the Digital

Arrest Agent's transcript risk band and officers can change it; status,

assignment, and staffing are updated by officers from the dashboard.



Mirrors `frontend/src/incidentDashboard.js` (`createIncident`,

`applyIncidentUpdate`), which the frontend uses when this backend is offline.

Keep the two in step.

"""

from __future__ import annotations



import itertools

import threading

import time

from typing import Any



from app.services.scam_detection import analyze_transcript
from app.services.incident_notifications import dispatch_incident_notifications



REGIONS = ["North Zone", "South Zone", "East Zone", "West Zone", "Central Zone"]

UNSPECIFIED_REGION = "Unspecified"

SEVERITIES = ["critical", "high", "medium", "low"]

STATUSES = ["new", "triaged", "in_progress", "escalated", "resolved"]



TITLE_MAX_LENGTH = 80



# In-memory, like `store.py` — swap for Postgres tables when moving beyond a

# single-process demo. Data resets when the server restarts.

_lock = threading.Lock()

_incident_id_counter = itertools.count(1)

_incidents: dict[str, dict[str, Any]] = {}

_staffing: dict[str, int] = {region: 0 for region in REGIONS}





def _now_ms() -> int:

    return int(time.time() * 1000)





def derive_title(description: str) -> str:

    text = " ".join(description.split())

    first_sentence = text.split(". ")[0]

    if len(first_sentence) <= TITLE_MAX_LENGTH:

        return first_sentence or "Untitled report"

    return first_sentence[: TITLE_MAX_LENGTH - 1].rstrip() + "…"





def create_incident(

    *,

    category: str,

    description: str,

    region: str | None = None,

    report_id: str | None = None,

    linked_account: str | None = None,

    now: int | None = None,

) -> dict[str, Any]:

    now = now if now is not None else _now_ms()

    risk_band = analyze_transcript(description)["risk_band"]
    severity = risk_band if risk_band in SEVERITIES else "low"



    with _lock:

        incident_id = f"INC-{next(_incident_id_counter):04d}"

        incident = {

            "id": incident_id,

            "report_id": report_id,

            "title": derive_title(description),

            "description": description,

            "category": category,

            "severity": severity,

            "previous_severity": None,

            "region": region if region in REGIONS else UNSPECIFIED_REGION,

            "status": "new",

            "assigned_to": None,

            "linked_account": linked_account or None,

            "opened_at": now,

            "first_response_at": None,

            "resolved_at": None,

            "updated_at": now,

            "version": 1,

            "notes": [],

        }

        _incidents[incident_id] = incident
        if severity == "critical":
            try:
                dispatch_incident_notifications(incident, "escalation", now=now)
            except Exception:
                pass

        return dict(incident)





def apply_update(incident: dict[str, Any], changes: dict[str, Any], now: int) -> dict[str, Any]:

    """Return a copy of `incident` with officer `changes` applied.



    The first officer action — assigning someone or moving the status off

    "new" — counts as the first response for response-target tracking.

    """

    updated = dict(incident)



    if "severity" in changes and changes["severity"] != incident["severity"]:

        updated["previous_severity"] = incident["severity"]

        updated["severity"] = changes["severity"]



    if "assigned_to" in changes:

        updated["assigned_to"] = (changes["assigned_to"] or "").strip() or None



    if "linked_account" in changes:

        updated["linked_account"] = (changes["linked_account"] or "").strip().upper() or None



    if "status" in changes:

        updated["status"] = changes["status"]

        updated["resolved_at"] = (incident["resolved_at"] or now) if changes["status"] == "resolved" else None



    if "notes" in changes and changes["notes"]:

        note_text = str(changes["notes"]).strip()

        if note_text:

            existing = list(incident.get("notes") or [])

            existing.append(note_text)

            updated["notes"] = existing



    if updated["first_response_at"] is None and (updated["assigned_to"] or updated["status"] != "new"):

        updated["first_response_at"] = now



    updated["version"] = incident.get("version", 1) + 1

    updated["updated_at"] = now



    return updated





def update_incident(

    incident_id: str,

    changes: dict[str, Any],

    now: int | None = None,

    expected_version: int | None = None,

    force: bool = False,

) -> dict[str, Any] | None:

    now = now if now is not None else _now_ms()

    with _lock:

        incident = _incidents.get(incident_id)

        if incident is None:

            return None



        current_version = incident.get("version", 1)

        if expected_version is not None and not force:

            if current_version != expected_version:

                conflicting_fields = [

                    k for k, v in changes.items()

                    if k not in ("expected_version", "force", "notes")

                    and k in incident and incident[k] != v

                ]

                return {

                    "conflict": True,

                    "server_incident": dict(incident),

                    "expected_version": expected_version,

                    "current_version": current_version,

                    "conflicting_fields": conflicting_fields,

                }



        # Clean changes dictionary of internal flags

        cleaned_changes = {

            k: v for k, v in changes.items()

            if k not in ("expected_version", "force")

        }

        _incidents[incident_id] = apply_update(incident, cleaned_changes, now)
        updated_inc = _incidents[incident_id]
        old_assigned = incident.get("assigned_to")
        old_status = incident.get("status")
        old_severity = incident.get("severity")
        new_assigned = updated_inc.get("assigned_to")
        new_status = updated_inc.get("status")
        new_severity = updated_inc.get("severity")
        try:
            if new_assigned and new_assigned != old_assigned:
                if not old_assigned:
                    dispatch_incident_notifications(updated_inc, "assignment", now=now)
                else:
                    dispatch_incident_notifications(updated_inc, "reassignment", previous_assigned_to=old_assigned, now=now)
            if new_status == "escalated" and old_status != "escalated":
                dispatch_incident_notifications(updated_inc, "escalation", now=now)
            if new_severity == "critical" and old_severity != "critical":
                dispatch_incident_notifications(updated_inc, "supervisor_review", now=now)
        except Exception:
            pass

        return dict(_incidents[incident_id])





def sync_queue_items(items: list[dict[str, Any]]) -> dict[str, Any]:

    now = _now_ms()

    results = []

    applied = 0

    conflicts = 0

    failed = 0



    for item in items:

        queue_id = item.get("queue_id", "")

        action = item.get("action")



        if action == "create":

            payload = item.get("create_payload") or {}

            if isinstance(payload, dict):

                inc = create_incident(**payload, now=now)

            else:

                inc = create_incident(**payload.model_dump(), now=now)

            results.append({

                "queue_id": queue_id,

                "status": "applied",

                "incident": inc,

                "server_incident": None,

                "conflicting_fields": None,

                "error": None,

            })

            applied += 1



        elif action == "update":

            incident_id = item.get("incident_id")

            changes = item.get("changes") or {}

            if not isinstance(changes, dict):

                changes = changes.model_dump(exclude_unset=True, exclude_none=True)

            expected_version = item.get("expected_version")

            force = item.get("force", False)



            res = update_incident(

                incident_id,

                changes,

                now=now,

                expected_version=expected_version,

                force=force,

            )



            if res is None:

                results.append({

                    "queue_id": queue_id,

                    "status": "failed",

                    "incident": None,

                    "server_incident": None,

                    "conflicting_fields": None,

                    "error": f"Incident {incident_id} not found on server",

                })

                failed += 1

            elif isinstance(res, dict) and res.get("conflict"):

                results.append({

                    "queue_id": queue_id,

                    "status": "conflict",

                    "incident": None,

                    "server_incident": res["server_incident"],

                    "conflicting_fields": res["conflicting_fields"],

                    "error": f"Server has newer version (v{res['current_version']}) than field expected (v{res['expected_version']})",

                })

                conflicts += 1

            else:

                results.append({

                    "queue_id": queue_id,

                    "status": "applied",

                    "incident": res,

                    "server_incident": None,

                    "conflicting_fields": None,

                    "error": None,

                })

                applied += 1

        else:

            results.append({

                "queue_id": queue_id,

                "status": "failed",

                "incident": None,

                "server_incident": None,

                "conflicting_fields": None,

                "error": f"Unknown sync action: {action}",

            })

            failed += 1



    return {

        "results": results,

        "applied_count": applied,

        "conflict_count": conflicts,

        "failed_count": failed,

        "server_time": now,

    }





def set_staffing(region: str, officers_on_duty: int) -> bool:

    if region not in REGIONS:

        return False

    with _lock:

        _staffing[region] = officers_on_duty

    return True





def get_feed() -> dict[str, Any]:

    with _lock:

        return {

            "regions": list(REGIONS),

            "staffing": [{"region": r, "officers_on_duty": _staffing[r]} for r in REGIONS],

            "incidents": [dict(i) for i in _incidents.values()],

        }





def reset() -> None:

    """Clear all incidents and staffing. Used by tests."""

    global _incident_id_counter

    with _lock:

        _incidents.clear()
        _collaboration_notes.clear()

        _staffing.update({region: 0 for region in REGIONS})

        _incident_id_counter = itertools.count(1)


# ---------- Incident Resolution Quality Reviews ----------

def submit_resolution_review(
    incident_id: str,
    *,
    reviewer_id: str,
    decision: str,
    documentation_rating: int,
    feedback: str,
) -> dict[str, Any] | None:
    import copy
    import uuid
    from datetime import datetime, timezone

    reviewer_id = reviewer_id.strip()
    feedback = feedback.strip()

    if not reviewer_id:
        raise ValueError("Reviewer identity is required")
    if decision not in {"approved", "rejected"}:
        raise ValueError("Decision must be approved or rejected")
    if not isinstance(documentation_rating, int) or isinstance(documentation_rating, bool) or not 1 <= documentation_rating <= 5:
        raise ValueError("Documentation rating must be between 1 and 5")
    if not feedback or len(feedback) > 2000:
        raise ValueError("Feedback must contain 1 to 2000 characters")

    with _lock:
        incident = _incidents.get(incident_id)
        if incident is None:
            return None

        if incident.get("status") != "resolved" or incident.get("resolved_at") is None:
            raise ValueError("Only resolved incidents can be reviewed")

        review = {
            "review_id": str(uuid.uuid4()),
            "incident_id": incident_id,
            "reviewer_id": reviewer_id,
            "decision": decision,
            "documentation_rating": documentation_rating,
            "feedback": feedback,
            "reviewed_at": datetime.now(timezone.utc).isoformat(),
        }

        incident.setdefault("resolution_reviews", []).append(review)
        incident["resolution_review_status"] = decision
        incident["updated_at"] = int(datetime.now(timezone.utc).timestamp())
        incident["version"] = incident.get("version", 0) + 1

        return copy.deepcopy(review)


def get_incomplete_resolution_reviews() -> list[dict[str, Any]]:
    import copy

    with _lock:
        return [
            copy.deepcopy(incident)
            for incident in _incidents.values()
            if incident.get("status") == "resolved"
            and (
                not incident.get("resolution_reviews")
                or incident.get("resolution_review_status") == "rejected"
                or any(
                    review.get("documentation_rating", 5) < 3
                    for review in incident.get("resolution_reviews", [])
                )
            )
        ]


def get_resolution_review_statistics() -> dict[str, Any]:
    with _lock:
        resolved = [
            incident for incident in _incidents.values()
            if incident.get("status") == "resolved"
        ]

        reviews = [
            review
            for incident in resolved
            for review in incident.get("resolution_reviews", [])
        ]

        ratings = [
            review["documentation_rating"]
            for review in reviews
            if isinstance(review.get("documentation_rating"), int)
        ]

        approved = sum(review.get("decision") == "approved" for review in reviews)
        rejected = sum(review.get("decision") == "rejected" for review in reviews)

        return {
            "resolved_incidents": len(resolved),
            "total_reviews": len(reviews),
            "approved_reviews": approved,
            "rejected_reviews": rejected,
            "unreviewed_incidents": sum(
                not incident.get("resolution_reviews")
                for incident in resolved
            ),
            "average_documentation_rating": (
                round(sum(ratings) / len(ratings), 2) if ratings else None
            ),
        }



# ---------- Analyst Shift Handover ----------

_handover_records: list[dict[str, Any]] = []


def create_shift_handover(
    outgoing_analyst: str,
    incoming_analyst: str,
    summary: str,
    outstanding_actions: list[str],
) -> dict[str, Any]:
    import copy
    import uuid
    from datetime import datetime, timezone

    outgoing_analyst = outgoing_analyst.strip()
    incoming_analyst = incoming_analyst.strip()
    summary = summary.strip()

    if not outgoing_analyst or not incoming_analyst:
        raise ValueError("Both analyst identities are required")
    if outgoing_analyst == incoming_analyst:
        raise ValueError("Outgoing and incoming analysts must differ")
    if not summary or len(summary) > 2000:
        raise ValueError("Summary must contain 1 to 2000 characters")
    if not isinstance(outstanding_actions, list) or len(outstanding_actions) > 50:
        raise ValueError("Provide at most 50 outstanding actions")

    actions = [str(action).strip()[:500] for action in outstanding_actions]
    actions = [action for action in actions if action]

    with _lock:
        pending = [
            incident for incident in _incidents.values()
            if incident.get("assigned_to") == outgoing_analyst
            and incident.get("status") != "resolved"
        ]

        transferred_ids = []

        for incident in pending:
            incident["assigned_to"] = incoming_analyst
            incident["version"] = incident.get("version", 1) + 1
            incident["updated_at"] = _now_ms()
            transferred_ids.append(incident["id"])

        handover = {
            "handover_id": str(uuid.uuid4()),
            "outgoing_analyst": outgoing_analyst,
            "incoming_analyst": incoming_analyst,
            "summary": summary,
            "outstanding_actions": actions,
            "transferred_incident_ids": transferred_ids,
            "acknowledged": False,
            "acknowledged_at": None,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        _handover_records.append(handover)
        return copy.deepcopy(handover)


def acknowledge_shift_handover(
    handover_id: str,
    analyst_id: str,
) -> dict[str, Any] | None:
    import copy
    from datetime import datetime, timezone

    with _lock:
        handover = next(
            (
                item for item in _handover_records
                if item["handover_id"] == handover_id
            ),
            None,
        )

        if handover is None:
            return None

        if handover["incoming_analyst"] != analyst_id:
            raise PermissionError("Only the incoming analyst can acknowledge")

        if handover["acknowledged"]:
            raise ValueError("Handover has already been acknowledged")

        handover["acknowledged"] = True
        handover["acknowledged_at"] = datetime.now(timezone.utc).isoformat()

        return copy.deepcopy(handover)


def get_shift_handovers(analyst_id: str) -> list[dict[str, Any]]:
    import copy

    with _lock:
        return copy.deepcopy([
            item for item in _handover_records
            if (
                item["outgoing_analyst"] == analyst_id
                or item["incoming_analyst"] == analyst_id
            )
        ])

# ---------- Analyst Collaboration Notes (Issue #725) ----------

_collaboration_notes: dict[str, dict[str, Any]] = {}


def create_collaboration_note(
    incident_id: str,
    author_id: str,
    content: str,
) -> dict[str, Any] | None:
    import copy
    import re
    import uuid
    from datetime import datetime, timezone

    content = content.strip()
    if not content or len(content) > 2000:
        raise ValueError("Note must contain 1 to 2000 characters")

    now = datetime.now(timezone.utc).isoformat()
    mentions = sorted(set(re.findall(r"@([A-Za-z0-9_.-]+)", content)))

    with _lock:
        if incident_id not in _incidents:
            return None

        note = {
            "note_id": str(uuid.uuid4()),
            "incident_id": incident_id,
            "author_id": author_id,
            "content": content,
            "mentions": mentions,
            "version": 1,
            "versions": [],
            "created_at": now,
            "updated_at": now,
        }
        _collaboration_notes[note["note_id"]] = note
        return copy.deepcopy(note)


def get_collaboration_notes(
    incident_id: str,
) -> list[dict[str, Any]] | None:
    import copy

    with _lock:
        if incident_id not in _incidents:
            return None

        notes = [
            note for note in _collaboration_notes.values()
            if note["incident_id"] == incident_id
        ]
        return copy.deepcopy(notes)


def update_collaboration_note(
    note_id: str,
    analyst_id: str,
    content: str,
) -> dict[str, Any] | None:
    import copy
    import re
    from datetime import datetime, timezone

    content = content.strip()
    if not content or len(content) > 2000:
        raise ValueError("Note must contain 1 to 2000 characters")

    with _lock:
        note = _collaboration_notes.get(note_id)
        if note is None:
            return None

        if note["author_id"] != analyst_id:
            raise PermissionError("Only the note author can edit this note")

        now = datetime.now(timezone.utc).isoformat()

        note["versions"].append({
            "version": note["version"],
            "content": note["content"],
            "mentions": list(note["mentions"]),
            "edited_by": analyst_id,
            "saved_at": now,
        })

        note["content"] = content
        note["mentions"] = sorted(
            set(re.findall(r"@([A-Za-z0-9_.-]+)", content))
        )
        note["version"] += 1
        note["updated_at"] = now

        return copy.deepcopy(note)
