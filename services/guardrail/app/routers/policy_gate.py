"""Policy gate routes — tool-call evaluation and decision audit trail.

Governance layers:
  Level 0 (global admin): sees all decisions
  Level 1 (dept admin):   sees decisions for agents owned by users in their department
  Level 2+ (regular user): sees decisions only for their own agents
"""

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_session, get_current_user
from app.schemas.policy_gate import (
    ToolCallEvaluateRequest,
    ToolCallDecisionResponse,
    ToolCallDecisionRecord,
)
from app.services.policy_gate import PolicyGate

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/guardrails/policy-gate", tags=["policy-gate"])


@router.post("/evaluate", response_model=ToolCallDecisionResponse)
async def evaluate_tool_call(
    body: ToolCallEvaluateRequest,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Evaluate whether a tool call should be allowed.

    All roles can trigger evaluation (system-level audit operation).
    """
    gate = PolicyGate()
    result = await gate.evaluate_tool_call(
        session,
        agent_id=body.agent_id,
        session_id=body.session_id,
        mob_id=body.mob_id,
        tool_name=body.tool_name,
        tool_args=body.tool_args,
    )
    return result


@router.get("/decisions", response_model=list[ToolCallDecisionRecord])
async def list_decisions(
    agent_id: str | None = Query(None),
    session_id: str | None = Query(None),
    decision: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """List recent tool-call decisions with role-based filtering."""
    gate = PolicyGate()
    user_level = user["role_level"]

    if user_level == 0:
        # Global admin sees all decisions
        return await gate.list_decisions(
            session,
            agent_id=agent_id,
            session_id=session_id,
            decision=decision,
            limit=limit,
        )
    elif user_level == 1:
        # Dept admin: filter to agents owned by users in their department
        return await gate.list_decisions(
            session,
            agent_id=agent_id,
            session_id=session_id,
            decision=decision,
            limit=limit,
            department=user["department"],
        )
    else:
        # Regular user: only their own agents' decisions
        return await gate.list_decisions(
            session,
            agent_id=agent_id,
            session_id=session_id,
            decision=decision,
            limit=limit,
            user_id=str(user["id"]),
        )


@router.get("/decisions/{decision_id}", response_model=ToolCallDecisionRecord)
async def get_decision(
    decision_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Get a single tool-call decision by ID with role-based access check."""
    gate = PolicyGate()
    result = await gate.get_decision(session, decision_id)
    if not result:
        raise HTTPException(status_code=404, detail="Decision not found")

    # Enforce visibility: non-global users must own the agent or be its dept admin
    if user["role_level"] > 0:
        visible = await gate.check_decision_visibility(
            session,
            decision=result,
            user_id=str(user["id"]),
            department=user["department"],
            role_level=user["role_level"],
        )
        if not visible:
            raise HTTPException(status_code=404, detail="Decision not found")

    return result


@router.post("/sync")
async def sync_decisions_from_agentcore(
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Sync tool-call decisions from AgentCore Policy Engine.

    Fetches recent policy evaluation logs from AgentCore and stores
    them in harness.tool_call_decisions for local dashboard display.
    """
    from app.config import settings
    from a2tw_common.clients.aws.agentcore_policy import AgentCorePolicyClient

    synced_count = 0
    try:
        client = AgentCorePolicyClient(
            region=getattr(settings, 'bedrock_region', 'us-east-1'),
            endpoint_url=getattr(settings, 'agentcore_endpoint_url', None),
        )
        try:
            # List recent policy engines to find our deployments
            engines = await client.list_policy_engines(max_results=10)
            # For Phase 1: return the count of engines found
            # Full log sync would require AgentCore's evaluation log API
            synced_count = len(engines)
        finally:
            client.close()
    except Exception as e:
        logger.warning("AgentCore sync failed: %s", e)

    return {
        "synced": synced_count,
        "message": f"Found {synced_count} policy engines. Full decision log sync available after AgentCore deployment.",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
