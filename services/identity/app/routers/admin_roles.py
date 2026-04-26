"""Admin role management routes."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.dependencies import require_global_admin
from app.dependencies import get_session
from app.schemas.role import RoleCreate, RoleUpdate
from app.services.role_service import RoleService

router = APIRouter(prefix="/admin/roles", tags=["admin-roles"])


@router.get("")
async def list_roles(
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    svc = RoleService(session)
    return await svc.list_roles()


@router.post("", status_code=201)
async def create_role(
    body: RoleCreate,
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    svc = RoleService(session)
    return await svc.create_role(body.model_dump())


@router.get("/{role_id}")
async def get_role(
    role_id: str,
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    svc = RoleService(session)
    role = await svc.get_by_id(role_id)
    if not role:
        raise HTTPException(status_code=404, detail="Role not found")
    return role


@router.patch("/{role_id}")
async def update_role(
    role_id: str,
    body: RoleUpdate,
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    svc = RoleService(session)
    updated = await svc.update_role(role_id, body.model_dump(exclude_none=True))
    if not updated:
        raise HTTPException(status_code=404, detail="Role not found")
    return updated


@router.delete("/{role_id}", status_code=204)
async def delete_role(
    role_id: str,
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    svc = RoleService(session)
    try:
        deleted = await svc.delete_role(role_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not deleted:
        raise HTTPException(status_code=404, detail="Role not found")
