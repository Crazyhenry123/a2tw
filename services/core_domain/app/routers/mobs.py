"""MOB CRUD and member management routes."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.audit import AuditLogger
from a2tw_common.permissions import require_write_permission
from a2tw_common.quota import enforce_department_throttle
from app.dependencies import get_current_user, get_session
from app.schemas.executions import ExecuteRequest, ExecutionListResponse, ExecutionResponse, ExecutionStatusResponse
from app.schemas.mobs import MOBCreate, MOBListResponse, MOBMCPServerAdd, MOBMemberAdd, MOBResponse, MOBUpdate
from app.services.mob_orchestrator import MOBOrchestrator
from app.services.mob_service import MOBService

router = APIRouter(prefix="/mobs", tags=["mobs"])


@router.post("", status_code=201, response_model=MOBResponse)
async def create_mob(
    body: MOBCreate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "mobs", "create")
    await enforce_department_throttle(session, user["department"], "mobs")
    svc = MOBService(session)
    result = await svc.create_mob(user["id"], body.model_dump())
    await AuditLogger(session).log(user, "mob.create", "mob", result["id"], {"name": body.name})
    return result


@router.get("", response_model=MOBListResponse)
async def list_mobs(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = MOBService(session)
    items, total = await svc.list_mobs(user["id"], offset=offset, limit=limit)
    return {"items": items, "total": total, "offset": offset, "limit": limit}


@router.get("/{mob_id}", response_model=MOBResponse)
async def get_mob(
    mob_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = MOBService(session)
    mob = await svc.get_mob(mob_id, user_id=user["id"], role_level=user["role_level"])
    if not mob:
        raise HTTPException(status_code=404, detail="MOB not found")
    return mob


@router.patch("/{mob_id}", response_model=MOBResponse)
async def update_mob(
    mob_id: str,
    body: MOBUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "mobs", "update")
    svc = MOBService(session)
    updated = await svc.update_mob(mob_id, user["id"], body.model_dump(exclude_none=True))
    if not updated:
        raise HTTPException(status_code=404, detail="MOB not found")
    await AuditLogger(session).log(user, "mob.update", "mob", mob_id)
    return updated


@router.delete("/{mob_id}", status_code=204)
async def delete_mob(
    mob_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "mobs", "delete")
    svc = MOBService(session)
    if not await svc.delete_mob(mob_id, user["id"]):
        raise HTTPException(status_code=404, detail="MOB not found")
    await AuditLogger(session).log(user, "mob.delete", "mob", mob_id)


@router.post("/{mob_id}/members", response_model=MOBResponse)
async def add_member(
    mob_id: str,
    body: MOBMemberAdd,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "mobs", "update")
    svc = MOBService(session)
    result = await svc.add_member(
        mob_id,
        body.agent_id,
        role_in_mob=body.role_in_mob,
        execution_order=body.execution_order,
        user_id=user["id"],
        role_level=user["role_level"],
    )
    await AuditLogger(session).log(user, "mob.add_member", "mob", mob_id, {"agent_id": body.agent_id})
    return result


@router.delete("/{mob_id}/members/{agent_id}", response_model=MOBResponse)
async def remove_member(
    mob_id: str,
    agent_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "mobs", "update")
    svc = MOBService(session)
    result = await svc.remove_member(mob_id, agent_id, user_id=user["id"], role_level=user["role_level"])
    await AuditLogger(session).log(user, "mob.remove_member", "mob", mob_id, {"agent_id": agent_id})
    return result


@router.post("/{mob_id}/mcp-servers", response_model=MOBResponse)
async def add_mcp_server(
    mob_id: str,
    body: MOBMCPServerAdd,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "mobs", "update")
    svc = MOBService(session)
    result = await svc.add_mcp_server(mob_id, body.catalog_id, body.resource_name, user_id=user["id"], role_level=user["role_level"])
    await AuditLogger(session).log(user, "mob.add_mcp", "mob", mob_id, {"catalog_id": body.catalog_id})
    return result


@router.delete("/{mob_id}/mcp-servers/{catalog_id}", response_model=MOBResponse)
async def remove_mcp_server(
    mob_id: str,
    catalog_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "mobs", "update")
    svc = MOBService(session)
    result = await svc.remove_mcp_server(mob_id, catalog_id, user_id=user["id"], role_level=user["role_level"])
    await AuditLogger(session).log(user, "mob.remove_mcp", "mob", mob_id, {"catalog_id": catalog_id})
    return result


# ── Execution Endpoints ────────────────────────────────────────────


@router.post("/{mob_id}/execute", response_model=ExecutionResponse)
async def execute_mob(
    mob_id: str,
    body: ExecuteRequest,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "mobs", "execute")
    orchestrator = MOBOrchestrator(session)
    result = await orchestrator.execute(mob_id, user["id"], body.task_input)
    await AuditLogger(session).log(
        user, "mob.execute", "mob", mob_id,
        {"execution_id": result["execution_id"]},
    )
    return result


@router.get("/{mob_id}/executions", response_model=ExecutionListResponse)
async def list_executions(
    mob_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    orchestrator = MOBOrchestrator(session)
    items, total = await orchestrator.list_executions(mob_id, offset=offset, limit=limit)
    return {"items": items, "total": total, "offset": offset, "limit": limit}


@router.get(
    "/{mob_id}/executions/{execution_id}",
    response_model=ExecutionStatusResponse,
)
async def get_execution(
    mob_id: str,
    execution_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    orchestrator = MOBOrchestrator(session)
    execution = await orchestrator.get_execution(execution_id)
    if not execution or execution["mob_id"] != mob_id:
        raise HTTPException(status_code=404, detail="Execution not found")
    return execution


@router.post(
    "/{mob_id}/executions/{execution_id}/cancel",
    response_model=ExecutionStatusResponse,
)
async def cancel_execution(
    mob_id: str,
    execution_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "mobs", "execute")
    orchestrator = MOBOrchestrator(session)
    cancelled = await orchestrator.cancel_execution(execution_id)
    if not cancelled:
        raise HTTPException(
            status_code=404,
            detail="Execution not found or not in running state",
        )
    await AuditLogger(session).log(
        user, "mob.cancel_execution", "mob", mob_id,
        {"execution_id": execution_id},
    )
    execution = await orchestrator.get_execution(execution_id)
    return execution
