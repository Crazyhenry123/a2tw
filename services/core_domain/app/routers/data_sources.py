"""Data Source CRUD and MOB/Workspace binding routes."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.audit import AuditLogger
from a2tw_common.permissions import require_write_permission
from app.dependencies import get_session, get_current_user
from app.schemas.data_sources import (
    DataSourceCreate, DataSourceUpdate, DataSourceResponse,
    DataSourceListResponse,
)
from app.services.data_source_service import DataSourceService

router = APIRouter(prefix="/data-sources", tags=["data-sources"])


@router.post("", status_code=201, response_model=DataSourceResponse)
async def create_data_source(
    body: DataSourceCreate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "workspaces", "create")
    svc = DataSourceService(session)
    result = await svc.create_data_source(user["id"], body.model_dump())
    await AuditLogger(session).log(user, "data_source.create", "data_source", result["id"], {"name": body.name})
    return result


@router.get("", response_model=DataSourceListResponse)
async def list_data_sources(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    source_type: str | None = Query(None),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = DataSourceService(session)
    return await svc.list_data_sources(
        user_id=user["id"], role_level=user["role_level"],
        offset=offset, limit=limit, source_type=source_type,
    )


@router.get("/{ds_id}", response_model=DataSourceResponse)
async def get_data_source(
    ds_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = DataSourceService(session)
    result = await svc.get_data_source(ds_id, user["id"], user["role_level"])
    if not result:
        raise HTTPException(status_code=404, detail="Data source not found")
    return result


@router.patch("/{ds_id}", response_model=DataSourceResponse)
async def update_data_source(
    ds_id: str,
    body: DataSourceUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "workspaces", "update")
    svc = DataSourceService(session)
    result = await svc.update_data_source(ds_id, user["id"], user["role_level"], body.model_dump(exclude_none=True))
    if not result:
        raise HTTPException(status_code=404, detail="Data source not found")
    await AuditLogger(session).log(user, "data_source.update", "data_source", ds_id)
    return result


@router.delete("/{ds_id}", status_code=204)
async def delete_data_source(
    ds_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "workspaces", "update")
    svc = DataSourceService(session)
    if not await svc.delete_data_source(ds_id, user["id"], user["role_level"]):
        raise HTTPException(status_code=404, detail="Data source not found")
    await AuditLogger(session).log(user, "data_source.delete", "data_source", ds_id)


# ------------------------------------------------------------------
# MOB Binding
# ------------------------------------------------------------------

@router.post("/{ds_id}/mobs", status_code=200)
async def bind_to_mob(
    ds_id: str,
    body: dict,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "workspaces", "update")
    svc = DataSourceService(session)
    ds = await svc.get_data_source(ds_id, user["id"], user["role_level"])
    if not ds:
        raise HTTPException(status_code=404, detail="Data source not found")
    await svc.bind_to_mob(ds_id, body["mob_id"])
    await AuditLogger(session).log(user, "data_source.bind_mob", "data_source", ds_id, {"mob_id": body["mob_id"]})
    return await svc.get_data_source(ds_id)


@router.delete("/{ds_id}/mobs/{mob_id}", status_code=200)
async def unbind_from_mob(
    ds_id: str,
    mob_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "workspaces", "update")
    svc = DataSourceService(session)
    if not await svc.unbind_from_mob(ds_id, mob_id):
        raise HTTPException(status_code=404, detail="Binding not found")
    return await svc.get_data_source(ds_id)


# ------------------------------------------------------------------
# Workspace Binding
# ------------------------------------------------------------------

@router.post("/{ds_id}/workspaces", status_code=200)
async def bind_to_workspace(
    ds_id: str,
    body: dict,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "workspaces", "update")
    svc = DataSourceService(session)
    ds = await svc.get_data_source(ds_id, user["id"], user["role_level"])
    if not ds:
        raise HTTPException(status_code=404, detail="Data source not found")
    await svc.bind_to_workspace(ds_id, body["workspace_id"])
    await AuditLogger(session).log(user, "data_source.bind_workspace", "data_source", ds_id, {"workspace_id": body["workspace_id"]})
    return await svc.get_data_source(ds_id)


@router.delete("/{ds_id}/workspaces/{ws_id}", status_code=200)
async def unbind_from_workspace(
    ds_id: str,
    ws_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "workspaces", "update")
    svc = DataSourceService(session)
    if not await svc.unbind_from_workspace(ds_id, ws_id):
        raise HTTPException(status_code=404, detail="Binding not found")
    return await svc.get_data_source(ds_id)
