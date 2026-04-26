"""Notification routes."""
from fastapi import APIRouter, Depends, HTTPException, Request
from app.dependencies import get_current_user
from app.schemas.notifications import NotificationResponse
from app.services import notification_store

router = APIRouter(prefix="/notifications", tags=["notifications"])

@router.get("", response_model=list[NotificationResponse])
async def list_notifications(
    request: Request,
    user: dict = Depends(get_current_user),
):
    return notification_store.list_for_user(request.app.state.notifications, user["id"])

@router.patch("/{notification_id}/read", response_model=NotificationResponse)
async def mark_notification_read(
    notification_id: str,
    request: Request,
    user: dict = Depends(get_current_user),
):
    result = notification_store.mark_read(request.app.state.notifications, notification_id)
    if not result:
        raise HTTPException(status_code=404, detail="Notification not found")
    return result

@router.get("/unread-count")
async def unread_count(
    request: Request,
    user: dict = Depends(get_current_user),
):
    count = notification_store.unread_count(request.app.state.notifications, user["id"])
    return {"unread_count": count}
