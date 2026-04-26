"""Guardrail config CRUD routes."""
from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.ext.asyncio import AsyncSession
from a2tw_common.audit import AuditLogger
from a2tw_common.permissions import require_write_permission
from app.dependencies import get_session, get_current_user
from app.schemas.guardrails import GuardrailCreate, GuardrailUpdate, GuardrailResponse
from app.services.guardrail_service import GuardrailService

router = APIRouter(prefix="/guardrails", tags=["guardrails"])

# Separate router to avoid path collision with /{guardrail_id}
meta_router = APIRouter(prefix="/guardrails-meta", tags=["guardrails-meta"])

@router.post("", status_code=201)
async def create_guardrail(
    body: GuardrailCreate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "guardrails", "manage")
    svc = GuardrailService(session)
    result = await svc.create_guardrail(owner_id=user["id"], data=body.model_dump())
    await AuditLogger(session).log(user, "guardrail.create", "guardrail", result["id"], {"name": body.name})
    return result

@router.get("")
async def list_guardrails(
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = GuardrailService(session)
    return await svc.list_guardrails(user["id"], role_level=user.get("role_level", 2))

@router.get("/{guardrail_id}")
async def get_guardrail(
    guardrail_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = GuardrailService(session)
    result = await svc.get_guardrail(guardrail_id, user_id=user["id"], role_level=user["role_level"])
    if not result:
        raise HTTPException(status_code=404, detail="Guardrail not found")
    return result

@router.patch("/{guardrail_id}", response_model=GuardrailResponse)
async def update_guardrail(
    guardrail_id: str,
    body: GuardrailUpdate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "guardrails", "manage")
    svc = GuardrailService(session)
    result = await svc.update_guardrail(
        guardrail_id, user_id=user["id"], role_level=user["role_level"],
        **body.model_dump(exclude_none=True),
    )
    if not result:
        raise HTTPException(status_code=404, detail="Guardrail not found")
    await AuditLogger(session).log(user, "guardrail.update", "guardrail", guardrail_id)
    return result

@router.delete("/{guardrail_id}", status_code=204)
async def delete_guardrail(
    guardrail_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "guardrails", "manage")
    svc = GuardrailService(session)
    if not await svc.delete_guardrail(guardrail_id, user_id=user["id"], role_level=user["role_level"]):
        raise HTTPException(status_code=404, detail="Guardrail not found")
    await AuditLogger(session).log(user, "guardrail.delete", "guardrail", guardrail_id)


@router.put("/{guardrail_id}/agents/{agent_id}", status_code=200)
async def bind_guardrail_to_agent(
    guardrail_id: str,
    agent_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "guardrails", "manage")
    svc = GuardrailService(session)
    await svc.bind_to_agent(guardrail_id, agent_id)
    await AuditLogger(session).log(user, "guardrail.bind_agent", "guardrail", guardrail_id, {"agent_id": agent_id})
    return {"status": "bound"}


@router.delete("/{guardrail_id}/agents/{agent_id}", status_code=200)
async def unbind_guardrail_from_agent(
    guardrail_id: str,
    agent_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "guardrails", "manage")
    svc = GuardrailService(session)
    if not await svc.unbind_from_agent(guardrail_id, agent_id):
        raise HTTPException(status_code=404, detail="Binding not found")
    return {"status": "unbound"}


@router.get("/agents/{agent_id}/guardrails")
async def get_agent_guardrails(
    agent_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = GuardrailService(session)
    return await svc.get_agent_guardrails(agent_id)


# ── Meta endpoints (separate prefix to avoid /{guardrail_id} collision) ──

@meta_router.get("/violations")
async def list_violations(
    guardrail_id: str | None = None,
    agent_id: str | None = None,
    limit: int = 50,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = GuardrailService(session)
    return await svc.list_violations(guardrail_id=guardrail_id, agent_id=agent_id, limit=min(limit, 200))


@meta_router.get("/mandatory")
async def get_mandatory_guardrails(
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    svc = GuardrailService(session)
    return await svc.get_mandatory_guardrails(role_level=user.get("role_level", 2))


@meta_router.post("/sync/{guardrail_id}")
async def sync_to_bedrock(
    guardrail_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Sync a guardrail to AWS Bedrock. Admin only."""
    if user.get("role_level", 99) > 1:
        raise HTTPException(status_code=403, detail="Admin access required")
    svc = GuardrailService(session)
    try:
        result = await svc.sync_to_bedrock(guardrail_id)
        return result
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Bedrock sync failed: {str(e)}")
