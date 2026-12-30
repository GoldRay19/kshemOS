"""API router for notification delivery center, channel preferences, and retries."""
from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel, Field

from app.services.notification_delivery import (
    DEFAULT_DELIVERY_PAGE_SIZE,
    MAX_DELIVERY_CURSOR_LENGTH,
    MAX_DELIVERY_PAGE_SIZE,
    notification_delivery_service,
)

router = APIRouter(prefix="/api/notifications/delivery", tags=["Notification Delivery Center"])


class PreferenceUpdateRequest(BaseModel):
    channel: str = Field(..., min_length=2, max_length=32)
    enabled: bool


class RetryRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=256)


@router.get("")
def list_my_deliveries(
    channel: str | None = None,
    status: str | None = None,
    page_size: int = Query(
        DEFAULT_DELIVERY_PAGE_SIZE,
        ge=1,
        le=MAX_DELIVERY_PAGE_SIZE,
    ),
    cursor: str | None = Query(None, max_length=MAX_DELIVERY_CURSOR_LENGTH),
    x_tenant_id: str = Header(...),
    x_actor_id: str = Header(...),
):
    try:
        return notification_delivery_service.list_for_recipient(
            tenant_id=x_tenant_id,
            recipient_id=x_actor_id,
            channel=channel,
            status=status,
            page_size=page_size,
            cursor=cursor,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/preferences")
def update_channel_preference(body: PreferenceUpdateRequest, x_actor_id: str = Header(...)):
    return notification_delivery_service.set_channel_preference(
        recipient_id=x_actor_id,
        channel=body.channel,
        enabled=body.enabled,
    )


@router.post("/{delivery_id}/retry")
def retry_failed_delivery(
    delivery_id: str,
    body: RetryRequest,
    x_tenant_id: str = Header(...),
    x_actor_id: str = Header(...),
):
    try:
        return notification_delivery_service.retry_delivery(
            delivery_id=delivery_id,
            tenant_id=x_tenant_id,
            actor_id=x_actor_id,
            reason=body.reason,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
