"""Deployment routes — real AgentCore integration."""

import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.permissions import require_write_permission
from app.config import settings
from app.dependencies import get_session, get_current_user
from app.schemas.deployments import BuildRequest, DeploymentResponse
from app.services.build_orchestrator import DeploymentOrchestrator, STEP_ORDER
from app.services.eval_runner import run_eval_gate
from app.services.runtime_invoker import RuntimeInvoker

router = APIRouter(prefix="/deployments", tags=["deployments"])


@router.post("/build", status_code=202, response_model=DeploymentResponse)
async def build_deployment(
    body: BuildRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "deployments", "manage")

    # Enforce the "one proposal = one package, must be signed" rule.
    # With migration 024 there's at most one package per proposal. Gate
    # the deploy on that row being in state ``signed`` — anything else
    # is surfaced as a 409 with an actionable hint so the UI doesn't
    # have to know the exact state machine.
    pkg_row = (await session.execute(text(
        "SELECT pkg_id, status FROM deployments.deployment_packages "
        " WHERE proposal_id = :pr"
    ), {"pr": body.proposal_id})).mappings().first()
    if pkg_row is None:
        raise HTTPException(
            status_code=409,
            detail="Build the package first before deploying.",
        )
    status = pkg_row["status"]
    if status == "deployed":
        raise HTTPException(
            status_code=409,
            detail=(
                "Package is already deployed. Create a new proposal "
                "revision to ship another change."
            ),
        )
    if status == "build_failed":
        raise HTTPException(
            status_code=409,
            detail=(
                "Package has unresolved build findings; resolve them "
                "before deploying."
            ),
        )
    if status != "signed":
        raise HTTPException(
            status_code=409,
            detail="Sign the package before deploying.",
        )

    # Insert the ``building`` row + first event synchronously so the
    # client gets a real deployment_id back. Then run the pipeline in
    # an asyncio background task using its own DB session (the
    # request-scoped session closes when this handler returns).
    orchestrator = DeploymentOrchestrator(
        session=session,
        region=settings.bedrock_region,
        endpoint_url=settings.agentcore_endpoint_url or None,
    )
    record = await orchestrator.create_build_record(
        user_id=user["id"],
        proposal_id=body.proposal_id,
        workspace_id=body.workspace_id,
    )
    await session.commit()

    pkg_id = str(pkg_row["pkg_id"])
    session_factory = request.app.state.session_factory

    async def _run_pipeline_background(bg_record: dict, pkg: str) -> None:
        async with session_factory() as bg_session:
            bg_orchestrator = DeploymentOrchestrator(
                session=bg_session,
                region=settings.bedrock_region,
                endpoint_url=settings.agentcore_endpoint_url or None,
            )
            try:
                result = await bg_orchestrator.run_steps_from_start(bg_record)
                if result.get("status") == "deployed":
                    await bg_session.execute(text(
                        "UPDATE deployments.deployment_packages "
                        "   SET status = 'deployed', deployment_id = :did "
                        " WHERE pkg_id = :pkg"
                    ), {"did": result["id"], "pkg": pkg})
                    await bg_session.commit()
            except Exception:
                # The orchestrator already marks the deployment row
                # 'failed' on step errors via the event emitter; an
                # uncaught exception here means something deeper.
                import logging
                logging.getLogger(__name__).exception(
                    "Deployment pipeline crashed for deployment_id=%s",
                    bg_record.get("id"),
                )

    asyncio.create_task(_run_pipeline_background(dict(record), pkg_id))
    return record


@router.get("", response_model=list[DeploymentResponse])
async def list_deployments_route(
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    q = "SELECT * FROM deployments.deployments"
    params: dict = {}
    if user["role_level"] > 1:
        q += " WHERE user_id = :uid"
        params["uid"] = user["id"]
    q += " ORDER BY started_at DESC LIMIT 50"
    result = await session.execute(text(q), params)
    return [_row_to_dict(r) for r in result.mappings()]


@router.get("/{deployment_id}", response_model=DeploymentResponse)
async def get_deployment_route(
    deployment_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    result = await session.execute(text(
        "SELECT * FROM deployments.deployments WHERE id = :id"
    ), {"id": deployment_id})
    record = result.mappings().first()
    if not record:
        raise HTTPException(status_code=404, detail="Deployment not found")
    if user["role_level"] > 1 and str(record["user_id"]) != user["id"]:
        raise HTTPException(status_code=404, detail="Deployment not found")
    return _row_to_dict(record)


@router.post("/eval", status_code=200)
async def run_evaluation(
    body: dict,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Run pre-deploy evaluation independently (without triggering full deploy)."""
    workspace_id = body.get("workspace_id")
    proposal_id = body.get("proposal_id")
    if not workspace_id or not proposal_id:
        raise HTTPException(status_code=422, detail="workspace_id and proposal_id required")

    result = await run_eval_gate(
        session,
        workspace_id=workspace_id,
        proposal_id=proposal_id,
        triggered_by=user["id"],
    )
    return result


@router.get("/eval/{eval_run_id}")
async def get_eval_result(
    eval_run_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Get evaluation run results with individual task details."""
    result = await session.execute(text(
        "SELECT id, workspace_id, eval_type, status, summary, started_at, completed_at"
        " FROM harness.eval_runs WHERE id = :id"
    ), {"id": eval_run_id})
    row = result.mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Eval run not found")

    # Fetch per-metric results
    metrics_r = await session.execute(text(
        "SELECT metric_name, metric_value, threshold, passed, detail"
        " FROM harness.eval_results WHERE eval_run_id = :rid ORDER BY evaluated_at"
    ), {"rid": eval_run_id})
    metrics = [
        {"metric": r["metric_name"], "value": float(r["metric_value"]) if r["metric_value"] else 0,
         "threshold": float(r["threshold"]) if r["threshold"] else 0, "passed": r["passed"],
         "detail": r["detail"]}
        for r in metrics_r.mappings()
    ]

    # Fetch individual tasks (safety probes, etc.)
    tasks_r = await session.execute(text(
        "SELECT id, task_description, expected_outcome, actual_outcome, grader_type,"
        " grader_result, passed, tokens_used, latency_ms"
        " FROM harness.eval_tasks WHERE eval_run_id = :rid ORDER BY created_at"
    ), {"rid": eval_run_id})
    tasks = [
        {"id": str(r["id"]), "description": r["task_description"],
         "expected": r["expected_outcome"], "actual": r["actual_outcome"],
         "grader": r["grader_type"], "result": r["grader_result"],
         "passed": r["passed"]}
        for r in tasks_r.mappings()
    ]

    return {
        "id": str(row["id"]),
        "workspace_id": str(row["workspace_id"]),
        "eval_type": row["eval_type"],
        "status": row["status"],
        "summary": row["summary"],
        "metrics": metrics,
        "tasks": tasks,
        "started_at": row["started_at"].isoformat() if row["started_at"] else None,
        "completed_at": row["completed_at"].isoformat() if row["completed_at"] else None,
    }


@router.post("/{deployment_id}/invoke")
async def invoke_deployment(
    deployment_id: str,
    body: dict,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Invoke a deployed agent system with user input."""
    invoker = RuntimeInvoker(
        region=settings.bedrock_region,
        endpoint_url=settings.agentcore_endpoint_url or None,
    )
    result = await invoker.invoke(
        session=session,
        deployment_id=deployment_id,
        user_input=body.get("input", body.get("message", "")),
        session_id=body.get("session_id"),
    )
    return result


def _row_to_dict(r) -> dict:
    return {
        "id": str(r["id"]),
        "proposal_id": str(r["proposal_id"]),
        "workspace_id": str(r["workspace_id"]),
        "user_id": str(r["user_id"]),
        "status": r["status"],
        "current_step": r.get("current_step", ""),
        "total_steps": 8,
        "started_at": r["started_at"],
        "completed_at": r.get("completed_at"),
        "agentcore_resources": r.get("agentcore_resources", {}),
        "error": r.get("error"),
        "checkpoint_step": r.get("checkpoint_step"),
        "retry_count": int(r.get("retry_count") or 0),
    }


# ─────────────────────────────────────────────────────────────────────────────
# Phase 5 (PR 3): deployment events — timeline fetch, SSE stream, per-step retry.
# ─────────────────────────────────────────────────────────────────────────────


def _event_to_dict(row) -> dict:
    detail = row["detail"]
    if detail is not None and not isinstance(detail, dict):
        try:
            detail = json.loads(detail)
        except (TypeError, ValueError):
            detail = {}
    return {
        "sequence_num": int(row["sequence_num"]),
        "step": row["step"],
        "substep": row["substep"],
        "level": row["level"],
        "message": row["message"],
        "detail": detail or {},
        "created_at": row["created_at"].isoformat() if row["created_at"] else None,
    }


async def _check_deployment_access(
    session: AsyncSession, deployment_id: str, user: dict,
) -> dict:
    """Return deployment row or raise 404 if missing / not visible to user.

    Level 0-1 see all deployments; level 2+ see only their own. We return
    404 (not 403) on both missing and access-denied so users can't probe
    UUIDs for existence.
    """
    result = await session.execute(
        text("SELECT id, status, user_id FROM deployments.deployments WHERE id = :id"),
        {"id": deployment_id},
    )
    row = result.mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Deployment not found")
    if user["role_level"] > 1 and str(row["user_id"]) != user["id"]:
        raise HTTPException(status_code=404, detail="Deployment not found")
    return dict(row)


@router.get("/{deployment_id}/events")
async def list_deployment_events(
    deployment_id: str,
    since: int = 0,
    limit: int = 500,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Non-streaming fetch of deployment events (cursor pagination by sequence_num).

    Used by the timeline UI to populate the initial backlog before subscribing
    to the SSE stream.
    """
    await _check_deployment_access(session, deployment_id, user)
    limit = max(1, min(limit, 1000))
    result = await session.execute(
        text(
            "SELECT sequence_num, step, substep, level, message, detail, created_at "
            "FROM deployments.deployment_events "
            "WHERE deployment_id = :did AND sequence_num > :since "
            "ORDER BY sequence_num ASC LIMIT :lim"
        ),
        {"did": deployment_id, "since": since, "lim": limit},
    )
    return {"events": [_event_to_dict(r) for r in result.mappings()]}


@router.get("/{deployment_id}/events/stream")
async def stream_deployment_events(
    deployment_id: str,
    request: Request,
    since: int = 0,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """SSE stream of deployment_events. ``since`` is a sequence_num cursor.

    Terminates when the deployment reaches a terminal state
    (deployed/failed/stopped) or when the client disconnects. Emits a
    keep-alive comment every ~15s to prevent proxies from closing idle
    connections.
    """
    await _check_deployment_access(session, deployment_id, user)

    async def event_generator():
        last_seq = since
        idle_ticks = 0
        while True:
            if await request.is_disconnected():
                break

            rows = await session.execute(
                text(
                    "SELECT sequence_num, step, substep, level, message, detail, created_at "
                    "FROM deployments.deployment_events "
                    "WHERE deployment_id = :did AND sequence_num > :last "
                    "ORDER BY sequence_num ASC LIMIT 100"
                ),
                {"did": deployment_id, "last": last_seq},
            )
            emitted = False
            for row in rows.mappings():
                payload = _event_to_dict(row)
                yield f"data: {json.dumps(payload, default=str)}\n\n"
                last_seq = int(row["sequence_num"])
                emitted = True

            dep = await session.execute(
                text("SELECT status FROM deployments.deployments WHERE id = :id"),
                {"id": deployment_id},
            )
            status = dep.scalar()
            if status in ("deployed", "failed", "stopped"):
                yield f"event: end\ndata: {json.dumps({'status': status})}\n\n"
                break

            if not emitted:
                idle_ticks += 1
                if idle_ticks % 15 == 0:
                    yield ": keep-alive\n\n"
            else:
                idle_ticks = 0
            await asyncio.sleep(1)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/{deployment_id}/retry-from/{step}", response_model=DeploymentResponse)
async def retry_from_step(
    deployment_id: str,
    step: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Resume a deployment from ``step``, reusing already-created AgentCore resources."""
    require_write_permission(user, "deployments", "manage")
    if step not in STEP_ORDER:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown step '{step}'. Valid steps: {', '.join(STEP_ORDER)}",
        )
    await _check_deployment_access(session, deployment_id, user)

    orchestrator = DeploymentOrchestrator(
        session=session,
        region=settings.bedrock_region,
        endpoint_url=settings.agentcore_endpoint_url or None,
    )
    record = await orchestrator.run_from_step(deployment_id=deployment_id, start_from=step)
    return record
