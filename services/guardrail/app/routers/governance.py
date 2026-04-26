"""Governance routes: violations, mandatory guardrails.

Separate router to avoid path collision with /{guardrail_id} in CRUD router.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_session, get_current_user
from app.services.guardrail_service import GuardrailService

router = APIRouter(prefix="/guardrail-governance", tags=["governance"])


@router.get("/violations")
async def list_violations(
    guardrail_id: str | None = Query(None),
    agent_id: str | None = Query(None),
    limit: int = Query(50, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """List guardrail violations, optionally filtered."""
    svc = GuardrailService(session)
    return await svc.list_violations(
        guardrail_id=guardrail_id,
        agent_id=agent_id,
        limit=limit,
    )


@router.get("/mandatory")
async def get_mandatory_guardrails(
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Get all organization-level mandatory guardrails."""
    svc = GuardrailService(session)
    return await svc.get_mandatory_guardrails()
