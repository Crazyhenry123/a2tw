"""Workspace CRUD, MOB assignment, and readiness routes."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.audit import AuditLogger
from a2tw_common.permissions import require_write_permission
from a2tw_common.quota import check_user_quota, consume_user_quota, enforce_department_throttle, enforce_workspace_mob_limit, release_user_quota
from app.dependencies import get_current_user, get_session
from app.schemas.workspaces import ReadinessResult, WorkspaceCreate, WorkspaceCredentialAssignment, WorkspaceKBAssignment, WorkspaceListResponse, WorkspaceMOBAssignment, WorkspaceResponse, WorkspaceUpdate
from app.services.workspace_readiness import WorkspaceReadinessChecker
from app.services.workspace_service import WorkspaceService

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


@router.post("", status_code=201, response_model=WorkspaceResponse)
async def create_workspace(
    body: WorkspaceCreate,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "workspaces", "create")
    await check_user_quota(request.app.state.identity_client, user["id"], "workspaces")
    await enforce_department_throttle(session, user["department"], "workspaces")
    svc = WorkspaceService(session)
    result = await svc.create_workspace(user["id"], body.model_dump())
    await consume_user_quota(request.app.state.identity_client, user["id"], "workspaces")
    await AuditLogger(session).log(user, "workspace.create", "workspace", result["id"], {"name": body.name})
    return result


@router.get("", response_model=WorkspaceListResponse)
async def list_workspaces(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = WorkspaceService(session)
    items, total = await svc.list_workspaces(user["id"], offset=offset, limit=limit)
    return {"items": items, "total": total, "offset": offset, "limit": limit}


@router.get("/{ws_id}", response_model=WorkspaceResponse)
async def get_workspace(
    ws_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = WorkspaceService(session)
    ws = await svc.get_workspace(ws_id, user_id=user["id"], role_level=user["role_level"])
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return ws


@router.patch("/{ws_id}", response_model=WorkspaceResponse)
async def update_workspace(
    ws_id: str,
    body: WorkspaceUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "workspaces", "update")
    svc = WorkspaceService(session)
    updated = await svc.update_workspace(ws_id, user["id"], body.model_dump(exclude_none=True))
    if not updated:
        raise HTTPException(status_code=404, detail="Workspace not found")
    await AuditLogger(session).log(user, "workspace.update", "workspace", ws_id)
    return updated


@router.delete("/{ws_id}", status_code=204)
async def delete_workspace(
    ws_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "workspaces", "delete")
    svc = WorkspaceService(session)
    if not await svc.delete_workspace(ws_id, user["id"]):
        raise HTTPException(status_code=404, detail="Workspace not found")
    await release_user_quota(request.app.state.identity_client, user["id"], "workspaces")
    await AuditLogger(session).log(user, "workspace.delete", "workspace", ws_id)


@router.post("/{ws_id}/mobs", response_model=WorkspaceResponse)
async def assign_mob(
    ws_id: str,
    body: WorkspaceMOBAssignment,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "workspaces", "update")
    await enforce_workspace_mob_limit(session, request.app.state.identity_client, user["id"], ws_id)
    svc = WorkspaceService(session)
    result = await svc.assign_mob(ws_id, body.mob_id, user_id=user["id"], role_level=user["role_level"])
    await AuditLogger(session).log(user, "workspace.assign_mob", "workspace", ws_id, {"mob_id": body.mob_id})
    return result


@router.delete("/{ws_id}/mobs/{mob_id}", response_model=WorkspaceResponse)
async def remove_mob(
    ws_id: str,
    mob_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "workspaces", "update")
    svc = WorkspaceService(session)
    result = await svc.remove_mob(ws_id, mob_id, user_id=user["id"], role_level=user["role_level"])
    await AuditLogger(session).log(user, "workspace.remove_mob", "workspace", ws_id, {"mob_id": mob_id})
    return result


@router.post("/{ws_id}/credentials", response_model=WorkspaceResponse)
async def assign_credential(
    ws_id: str,
    body: WorkspaceCredentialAssignment,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "workspaces", "update")
    svc = WorkspaceService(session)
    result = await svc.assign_credential(
        ws_id, body.resource_name, body.resource_type,
        user_id=user["id"], role_level=user["role_level"],
    )
    await AuditLogger(session).log(user, "workspace.assign_credential", "workspace", ws_id, {"resource_name": body.resource_name})
    return result


@router.delete("/{ws_id}/credentials/{resource_name}", response_model=WorkspaceResponse)
async def remove_credential(
    ws_id: str,
    resource_name: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "workspaces", "update")
    svc = WorkspaceService(session)
    result = await svc.remove_credential(ws_id, resource_name, user_id=user["id"], role_level=user["role_level"])
    await AuditLogger(session).log(user, "workspace.remove_credential", "workspace", ws_id, {"resource_name": resource_name})
    return result


@router.post("/{ws_id}/knowledge-bases", response_model=WorkspaceResponse)
async def assign_knowledge_base(
    ws_id: str,
    body: WorkspaceKBAssignment,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "workspaces", "update")
    svc = WorkspaceService(session)
    result = await svc.assign_knowledge_base(ws_id, body.knowledge_base_id, user_id=user["id"], role_level=user["role_level"])
    await AuditLogger(session).log(user, "workspace.assign_kb", "workspace", ws_id, {"kb_id": body.knowledge_base_id})
    return result


@router.delete("/{ws_id}/knowledge-bases/{kb_id}", response_model=WorkspaceResponse)
async def remove_knowledge_base(
    ws_id: str,
    kb_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "workspaces", "update")
    svc = WorkspaceService(session)
    result = await svc.remove_knowledge_base(ws_id, kb_id, user_id=user["id"], role_level=user["role_level"])
    await AuditLogger(session).log(user, "workspace.remove_kb", "workspace", ws_id, {"kb_id": kb_id})
    return result


@router.get("/{ws_id}/readiness", response_model=ReadinessResult)
async def check_readiness(
    ws_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    # Verify ownership before checking readiness
    svc = WorkspaceService(session)
    ws = await svc.get_workspace(ws_id, user_id=user["id"], role_level=user["role_level"])
    if not ws:
        raise HTTPException(status_code=404, detail="Workspace not found")
    checker = WorkspaceReadinessChecker(session)
    return await checker.check(ws_id)
