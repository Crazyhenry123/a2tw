"""Audit event routes."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_session
from app.services.audit_query import AuditQueryService

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/events")
async def list_audit_events(
    action: str | None = None,
    resource_type: str | None = None,
    department: str | None = None,
    actor_id: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    # Normal users see only their own events
    if user["role_level"] > 1:
        actor_id = user["id"]
    # Dept admins see only their department's events
    elif user["role_level"] == 1:
        department = user["department"]

    svc = AuditQueryService(session)
    items, total = await svc.get_events(
        action=action,
        resource_type=resource_type,
        department=department,
        actor_id=actor_id,
        offset=offset,
        limit=limit,
    )
    return {"items": items, "total": total, "offset": offset, "limit": limit}
