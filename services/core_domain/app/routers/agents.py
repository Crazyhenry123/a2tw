"""Agent CRUD routes."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.audit import AuditLogger
from a2tw_common.permissions import require_write_permission
from a2tw_common.quota import check_user_quota, consume_user_quota, enforce_department_throttle, release_user_quota
from app.dependencies import get_current_user, get_session
from app.schemas.agents import AgentCreate, AgentListResponse, AgentResponse, AgentUpdate, HarnessConfig, SkillBindRequest
from app.services.agent_service import AgentService

router = APIRouter(prefix="/agents", tags=["agents"])


@router.post("", status_code=201, response_model=AgentResponse)
async def create_agent(
    body: AgentCreate,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "agents", "create")
    await check_user_quota(request.app.state.identity_client, user["id"], "agents")
    await enforce_department_throttle(session, user["department"], "agents")
    svc = AgentService(session)
    result = await svc.create_agent(user["id"], body.model_dump(), department=user["department"], role_level=user["role_level"])
    await consume_user_quota(request.app.state.identity_client, user["id"], "agents")
    await AuditLogger(session).log(user, "agent.create", "agent", result["id"], {"name": body.name})
    return result


@router.get("", response_model=AgentListResponse)
async def list_agents(
    status: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = AgentService(session)
    items, total = await svc.list_agents(user["id"], status=status, offset=offset, limit=limit)
    return {"items": items, "total": total, "offset": offset, "limit": limit}


@router.get("/{agent_id}", response_model=AgentResponse)
async def get_agent(
    agent_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = AgentService(session)
    agent = await svc.get_agent(agent_id, user_id=user["id"], role_level=user["role_level"])
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent


@router.patch("/{agent_id}", response_model=AgentResponse)
async def update_agent(
    agent_id: str,
    body: AgentUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "agents", "update")
    svc = AgentService(session)
    updated = await svc.update_agent(agent_id, user["id"], body.model_dump(exclude_none=True))
    if not updated:
        raise HTTPException(status_code=404, detail="Agent not found")
    await AuditLogger(session).log(user, "agent.update", "agent", agent_id)
    return updated


@router.delete("/{agent_id}", status_code=204)
async def delete_agent(
    agent_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "agents", "delete")
    svc = AgentService(session)
    if not await svc.delete_agent(agent_id, user["id"]):
        raise HTTPException(status_code=404, detail="Agent not found")
    await release_user_quota(request.app.state.identity_client, user["id"], "agents")
    await AuditLogger(session).log(user, "agent.delete", "agent", agent_id)


@router.put("/{agent_id}/skills", response_model=AgentResponse)
async def bind_skills(
    agent_id: str,
    body: SkillBindRequest,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "agents", "update")
    svc = AgentService(session)
    result = await svc.bind_skills(agent_id, body.skill_ids, user_id=user["id"], role_level=user["role_level"], department=user["department"])
    if not result:
        raise HTTPException(status_code=404, detail="Agent not found")
    await AuditLogger(session).log(user, "agent.bind_skills", "agent", agent_id, {"skill_ids": body.skill_ids})
    return result


@router.put("/{agent_id}/harness", response_model=AgentResponse)
async def update_harness(
    agent_id: str,
    body: HarnessConfig,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "agents", "update")
    svc = AgentService(session)
    result = await svc.update_harness(agent_id, body.model_dump(), user_id=user["id"], role_level=user["role_level"])
    if not result:
        raise HTTPException(status_code=404, detail="Agent not found")
    await AuditLogger(session).log(user, "agent.update_harness", "agent", agent_id)
    return result
