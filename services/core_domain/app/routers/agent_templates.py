"""Agent template routes."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_session
from app.schemas.agents import AgentFromTemplate, AgentResponse
from app.services.agent_service import AgentService
from app.services.agent_template_engine import AgentTemplateEngine

router = APIRouter(prefix="/agents", tags=["agent-templates"])
engine = AgentTemplateEngine()


@router.get("/templates")
async def list_templates(user: dict = Depends(get_current_user)):
    return {"templates": engine.get_templates()}


@router.get("/templates/{template_id}")
async def get_template(
    template_id: str,
    user: dict = Depends(get_current_user),
):
    tmpl = engine.get_template(template_id)
    if not tmpl:
        raise HTTPException(status_code=404, detail="Template not found")
    return tmpl


@router.post("/from-template", status_code=201, response_model=AgentResponse)
async def create_from_template(
    body: AgentFromTemplate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    try:
        agent_data = engine.render(body.template_id, body.name, body.customizations)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    svc = AgentService(session)
    return await svc.create_agent(user["id"], agent_data)
