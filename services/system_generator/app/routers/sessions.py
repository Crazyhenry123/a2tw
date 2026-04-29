"""Generation session routes."""

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_session, get_current_user, get_redis
from app.schemas.sessions import SessionCreate, MessageRequest, SessionResponse
from app.schemas.checkpoints import (
    CheckpointCreate,
    CheckpointDetail,
    CheckpointResponse,
    RollbackResponse,
)
from app.services import expert_agent_engine as engine
from app.services.budget_tracker import get_budget, extend_budget
from app.services.checkpoint_manager import CheckpointManager
from app.services.resource_analyzer import (
    build_workspace_context,
    list_workspace_mcp_servers,
    list_workspace_knowledge_bases,
)

router = APIRouter(prefix="/sessions", tags=["sessions"])


@router.get("/context/{workspace_id}")
async def get_agent_context(
    workspace_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
):
    """Return the same workspace context the Expert Agent sees.

    Powers the Studio sidebar so the user can inspect which skills, MCPs,
    guardrails, data sources, and knowledge bases the Agent has available
    before/while chatting. MCP servers and KBs come from the DB-sourced
    helpers; the rest is derived from build_workspace_context() which
    aggregates from sibling services + cache.
    """
    ctx = await build_workspace_context(workspace_id, user["id"], redis)
    mcps: list = []
    kbs: list = []
    try:
        mcps = await list_workspace_mcp_servers(session, workspace_id)
    except Exception:
        pass
    try:
        kbs = await list_workspace_knowledge_bases(session, workspace_id)
    except Exception:
        pass
    return {
        "workspace_id": workspace_id,
        "agents": ctx.get("agents", []),
        "mobs": ctx.get("mobs", []),
        "bound_skills": ctx.get("bound_skills", []),
        "guardrails": ctx.get("guardrails", []),
        "data_sources": ctx.get("data_sources", []),
        "knowledge_bases": kbs,
        "mcp_servers": mcps,
        "available_models": ctx.get("available_models", []),
        "aws_resources_count": len(ctx.get("aws_resources", [])),
    }


@router.get("", response_model=list[SessionResponse])
async def list_sessions(
    workspace_id: str = None,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """List sessions for a workspace, most recent first."""
    items = await engine.list_sessions(session, user["id"], workspace_id=workspace_id)
    return items


@router.post("", status_code=201, response_model=SessionResponse)
async def create_session(
    body: SessionCreate,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
):
    return await engine.create_session(
        session, user["id"], body.workspace_id, body.initial_message,
        redis_client=redis,
    )


@router.get("/{session_id}", response_model=SessionResponse)
async def get_session_route(
    session_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    result = await engine.get_session(session, session_id)
    if not result:
        raise HTTPException(status_code=404, detail="Session not found")
    return result


@router.post("/{session_id}/message", response_model=SessionResponse)
async def send_message(
    session_id: str,
    body: MessageRequest,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
):
    result = await engine.send_message(session, session_id, body.content, redis_client=redis, user=user)
    if not result:
        raise HTTPException(status_code=404, detail="Session not found")
    return result


@router.post("/{session_id}/stream")
async def stream_message(
    session_id: str,
    body: MessageRequest,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
):
    """SSE streaming endpoint for Expert Agent responses."""

    async def event_generator():
        async for chunk in engine.stream_message(session, session_id, body.content, redis_client=redis, user=user):
            event_type = chunk.get("event", "chunk")
            data = chunk.get("data", "")
            # Text chunks: encode as JSON string. Meta events (done/proposal): already JSON strings, pass through.
            if event_type == "chunk":
                yield f"event: chunk\ndata: {json.dumps(data)}\n\n"
            else:
                yield f"event: {event_type}\ndata: {data}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{session_id}/budget")
async def get_session_budget(
    session_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Get token budget status for a session."""
    budget = await get_budget(session, session_id)
    if not budget:
        return {"token_budget": 50000, "token_spent": 0, "budget_remaining": 50000, "status": "active"}
    return budget


@router.post("/{session_id}/budget/extend")
async def extend_session_budget(
    session_id: str,
    body: dict,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Extend token budget (admin approval)."""
    additional = body.get("additional_tokens", 10000)
    result = await extend_budget(session, session_id, additional)
    if not result:
        raise HTTPException(status_code=404, detail="Session budget not found")
    return result


# ---------------------------------------------------------------------------
# Checkpoints
# ---------------------------------------------------------------------------

_checkpoint_mgr = CheckpointManager()


@router.post(
    "/{session_id}/checkpoints",
    status_code=201,
    response_model=CheckpointDetail,
)
async def create_checkpoint(
    session_id: str,
    body: CheckpointCreate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Create a manual checkpoint for a session."""
    # Verify session exists
    sess_data = await engine.get_session(session, session_id)
    if not sess_data:
        raise HTTPException(status_code=404, detail="Session not found")

    # Determine step_number from existing checkpoints
    existing = await _checkpoint_mgr.list_checkpoints(session, session_id)
    step_number = (existing[-1]["step_number"] + 1) if existing else 1

    # Build agent state from current session
    agent_state = await _checkpoint_mgr.build_agent_state(
        session, session_id, model_id="", system_prompt="",
    )

    checkpoint_id = await _checkpoint_mgr.create_checkpoint(
        session,
        session_id=session_id,
        step_number=step_number,
        agent_state=agent_state,
        tool_results={},
        is_rollback_point=body.is_rollback_point,
    )

    checkpoint = await _checkpoint_mgr.get_checkpoint(session, checkpoint_id)
    return checkpoint


@router.get(
    "/{session_id}/checkpoints",
    response_model=list[CheckpointResponse],
)
async def list_checkpoints(
    session_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """List checkpoints for a session."""
    sess_data = await engine.get_session(session, session_id)
    if not sess_data:
        raise HTTPException(status_code=404, detail="Session not found")

    checkpoints = await _checkpoint_mgr.list_checkpoints(session, session_id)
    return checkpoints


@router.post(
    "/{session_id}/rollback/{checkpoint_id}",
    response_model=RollbackResponse,
)
async def rollback_to_checkpoint(
    session_id: str,
    checkpoint_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Rollback a session to a specific checkpoint."""
    sess_data = await engine.get_session(session, session_id)
    if not sess_data:
        raise HTTPException(status_code=404, detail="Session not found")

    try:
        restored = await _checkpoint_mgr.rollback_to(session, session_id, checkpoint_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    return {
        "checkpoint_id": restored["id"],
        "session_id": restored["session_id"],
        "step_number": restored["step_number"],
        "restored_at": datetime.now(timezone.utc),
    }
