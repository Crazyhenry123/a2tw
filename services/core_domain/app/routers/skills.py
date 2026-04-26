"""Skill CRUD, approval, and marketplace routes."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_session, require_admin
from app.schemas.skills import SkillApprovalAction, SkillCreate, SkillListResponse, SkillResponse, SkillUpdate
from app.services.skill_service import SkillService

router = APIRouter(prefix="/skills", tags=["skills"])


@router.post("", status_code=201, response_model=SkillResponse)
async def create_skill(
    body: SkillCreate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = SkillService(session)
    return await svc.create_skill(user["id"], body.model_dump())


@router.get("", response_model=SkillListResponse)
async def list_skills(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = SkillService(session)
    items, total = await svc.list_skills(user["id"], offset=offset, limit=limit)
    return {"items": items, "total": total, "offset": offset, "limit": limit}


@router.get("/marketplace", response_model=SkillListResponse)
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
    svc = SkillService(session)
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


@router.get("/{skill_id}", response_model=SkillResponse)
async def get_skill(
    skill_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = SkillService(session)
    skill = await svc.get_skill(skill_id)
    if not skill:
        raise HTTPException(status_code=404, detail="Skill not found")
    return skill


@router.patch("/{skill_id}", response_model=SkillResponse)
async def update_skill(
    skill_id: str,
    body: SkillUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = SkillService(session)
    updated = await svc.update_skill(skill_id, user["id"], body.model_dump(exclude_none=True))
    if not updated:
        raise HTTPException(status_code=404, detail="Skill not found")
    return updated


@router.post("/{skill_id}/submit", response_model=SkillResponse)
async def submit_for_approval(
    skill_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = SkillService(session)
    result = await svc.submit_for_approval(skill_id, user["id"])
    if not result:
        raise HTTPException(status_code=404, detail="Skill not found")
    return result


@router.post("/{skill_id}/approve", response_model=SkillResponse)
async def approve_skill(
    skill_id: str,
    body: SkillApprovalAction | None = None,
    session: AsyncSession = Depends(get_session),
    admin: dict = Depends(require_admin),
):
    svc = SkillService(session)
    comment = body.comment if body else None
    result = await svc.approve_skill(skill_id, admin["id"], comment)
    if not result:
        raise HTTPException(status_code=404, detail="Skill not found")
    return result


@router.post("/{skill_id}/reject", response_model=SkillResponse)
async def reject_skill(
    skill_id: str,
    body: SkillApprovalAction,
    session: AsyncSession = Depends(get_session),
    admin: dict = Depends(require_admin),
):
    svc = SkillService(session)
    result = await svc.reject_skill(skill_id, admin["id"], body.comment)
    if not result:
        raise HTTPException(status_code=404, detail="Skill not found")
    return result
