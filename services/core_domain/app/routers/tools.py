"""Tool CRUD, approval, and marketplace routes."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_session, require_admin
from app.schemas.tools import ToolApprovalAction, ToolCreate, ToolListResponse, ToolResponse, ToolUpdate
from app.services.tool_service import ToolService

router = APIRouter(prefix="/tools", tags=["tools"])


@router.post("", status_code=201, response_model=ToolResponse)
async def create_tool(
    body: ToolCreate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = ToolService(session)
    return await svc.create_tool(user["id"], body.model_dump())


@router.get("", response_model=ToolListResponse)
async def list_tools(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = ToolService(session)
    items, total = await svc.list_tools(user["id"], offset=offset, limit=limit)
    return {"items": items, "total": total, "offset": offset, "limit": limit}


@router.get("/marketplace", response_model=ToolListResponse)
async def search_marketplace(
    category: str | None = None,
    role_type: str | None = None,
    source: str | None = None,
    query: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = ToolService(session)
    items, total = await svc.search_marketplace(
        department=user.get("department"),
        category=category,
        role_type=role_type,
        source=source,
        query=query,
        offset=offset,
        limit=limit,
    )
    return {"items": items, "total": total, "offset": offset, "limit": limit}


@router.get("/{tool_id}", response_model=ToolResponse)
async def get_tool(
    tool_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = ToolService(session)
    tool = await svc.get_tool(tool_id)
    if not tool:
        raise HTTPException(status_code=404, detail="Tool not found")
    return tool


@router.patch("/{tool_id}", response_model=ToolResponse)
async def update_tool(
    tool_id: str,
    body: ToolUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = ToolService(session)
    updated = await svc.update_tool(tool_id, user["id"], body.model_dump(exclude_none=True))
    if not updated:
        raise HTTPException(status_code=404, detail="Tool not found")
    return updated


@router.post("/{tool_id}/submit", response_model=ToolResponse)
async def submit_for_approval(
    tool_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = ToolService(session)
    result = await svc.submit_for_approval(tool_id, user["id"])
    if not result:
        raise HTTPException(status_code=404, detail="Tool not found")
    return result


@router.post("/{tool_id}/approve", response_model=ToolResponse)
async def approve_tool(
    tool_id: str,
    body: ToolApprovalAction | None = None,
    session: AsyncSession = Depends(get_session),
    admin: dict = Depends(require_admin),
):
    svc = ToolService(session)
    comment = body.comment if body else None
    result = await svc.approve_tool(tool_id, admin["id"], comment)
    if not result:
        raise HTTPException(status_code=404, detail="Tool not found")
    return result


@router.post("/{tool_id}/reject", response_model=ToolResponse)
async def reject_tool(
    tool_id: str,
    body: ToolApprovalAction,
    session: AsyncSession = Depends(get_session),
    admin: dict = Depends(require_admin),
):
    svc = ToolService(session)
    result = await svc.reject_tool(tool_id, admin["id"], body.comment)
    if not result:
        raise HTTPException(status_code=404, detail="Tool not found")
    return result
