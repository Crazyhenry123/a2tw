"""Tool-Lambda deployment routes (dept-admin workstation).

These routes live in the deployment service because they orchestrate
CodeBuild + Lambda — same responsibility as the existing agent-package build
pipeline. Dept-scope is enforced via the tool → owner → user.department
join, identical to Phase 3's pattern.
"""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.audit import AuditLogger
from a2tw_common.dept_scope import assert_owner_dept_scope
from a2tw_common.dependencies import require_dept_admin
from app.dependencies import get_session
from app.services.tool_lambda_builder import ToolLambdaBuilder, ToolLambdaBuildError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/tool-deploy", tags=["tool-deploy"])


# ---------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------


class DeployBody(BaseModel):
    tool_id: str
    version_id: str
    artifact_id: str
    lambda_timeout_seconds: int = Field(30, ge=1, le=900)
    lambda_memory_mb: int = Field(512, ge=128, le=10240)
    lambda_env: dict | None = None
    # Allow override per-deploy for phased rollouts (prod gets narrow role,
    # dev uses default). Still validated against org account allow-list.
    execution_role_arn: str | None = None


# ---------------------------------------------------------------------------
# Scope helpers (mirror Phase 3's tool-department join)
# ---------------------------------------------------------------------------


async def _assert_tool_dept_scope(
    session: AsyncSession, admin: dict, tool_id: str
) -> None:
    await assert_owner_dept_scope(
        session, admin,
        sql=(
            "SELECT u.department"
            " FROM tools.tools t"
            " JOIN identity.users u ON u.id = t.owner_id"
            " WHERE t.id = :tid"
        ),
        params={"tid": tool_id},
        not_found_detail="Tool not found",
        forbidden_detail="Not permitted for this department's tools",
    )


async def _assert_deployment_dept_scope(
    session: AsyncSession, admin: dict, deployment_id: str
) -> dict:
    return await assert_owner_dept_scope(
        session, admin,
        sql=(
            "SELECT d.id, d.tool_id, u.department"
            " FROM tools.tool_lambda_deployments d"
            " JOIN tools.tools t ON t.id = d.tool_id"
            " JOIN identity.users u ON u.id = t.owner_id"
            " WHERE d.id = :id"
        ),
        params={"id": deployment_id},
        not_found_detail="Deployment not found",
        forbidden_detail="Not permitted for this deployment",
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("/deployments", status_code=201)
async def start_tool_deploy(
    body: DeployBody,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Trigger a CodeBuild-backed Lambda deploy for a committed artifact."""
    await _assert_tool_dept_scope(session, admin, body.tool_id)
    builder = ToolLambdaBuilder(session)
    try:
        result = await builder.start_build(
            tool_id=body.tool_id,
            version_id=body.version_id,
            artifact_id=body.artifact_id,
            triggered_by=admin["id"],
            lambda_timeout_seconds=body.lambda_timeout_seconds,
            lambda_memory_mb=body.lambda_memory_mb,
            lambda_env=body.lambda_env,
            execution_role_arn=body.execution_role_arn,
        )
    except ToolLambdaBuildError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    await AuditLogger(session).log(
        admin, "tool.lambda.deploy_triggered", "tool_lambda_deployment", result["id"],
        {"tool_id": body.tool_id, "artifact_id": body.artifact_id,
         "function_name": result["lambda_function_name"]},
    )
    return result


@router.get("/deployments/{deployment_id}")
async def get_tool_deployment(
    deployment_id: str,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Return the current deployment row (refreshed from CodeBuild)."""
    await _assert_deployment_dept_scope(session, admin, deployment_id)
    # Read status before refresh so we can audit the transition.
    prior = (
        await session.execute(
            text("SELECT status FROM tools.tool_lambda_deployments WHERE id = :id"),
            {"id": deployment_id},
        )
    ).scalar_one_or_none()
    builder = ToolLambdaBuilder(session)
    try:
        result = await builder.refresh_deployment(deployment_id=deployment_id)
    except ToolLambdaBuildError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    # Audit only terminal-state transitions, not every poll (otherwise a
    # noisy UI pollster spams the audit log).
    if prior != result.get("status") and result.get("status") in ("succeeded", "failed", "cancelled"):
        await AuditLogger(session).log(
            admin, f"tool.lambda.deploy_{result['status']}",
            "tool_lambda_deployment", deployment_id,
            {"lambda_function_arn": result.get("lambda_function_arn")},
        )
    return result


@router.get("/deployments/{deployment_id}/stream")
async def stream_tool_deployment(
    deployment_id: str,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """SSE endpoint — polls CodeBuild every ~3s and emits state transitions.

    Stops when status becomes terminal (succeeded / failed / cancelled) or
    after 15 minutes to avoid stuck streams. The deployment row is always
    the authoritative source — this stream is convenience, not primary.
    """
    await _assert_deployment_dept_scope(session, admin, deployment_id)

    async def event_generator():
        builder = ToolLambdaBuilder(session)
        last_status = None
        # Hard cap: 15 min * 3s ≈ 300 polls.
        for _ in range(300):
            try:
                snap = await builder.refresh_deployment(deployment_id=deployment_id)
            except ToolLambdaBuildError as e:
                yield f"event: error\ndata: {json.dumps({'error': str(e)})}\n\n"
                return
            status = snap.get("status")
            if status != last_status:
                yield f"event: status\ndata: {json.dumps(snap)}\n\n"
                last_status = status
            if status in ("succeeded", "failed", "cancelled"):
                yield f"event: done\ndata: {json.dumps(snap)}\n\n"
                return
            await asyncio.sleep(3)
        yield f"event: timeout\ndata: {json.dumps({'deployment_id': deployment_id})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
