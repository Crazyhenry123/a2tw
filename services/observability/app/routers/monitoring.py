"""Monitoring routes — live metrics, logs, runtime status for deployed agents.

Surfaces Bedrock AgentCore telemetry to the Operations → Monitoring UI.
Reads CloudWatch metrics, CloudWatch Logs, and the AgentCore control
plane on every request; no ingest loop / no local cache (Bedrock is
already the source of truth).
"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_session
from app.schemas.monitoring import (
    DeploymentSummary,
    LogsResponse,
    MetricsResponse,
    RuntimeStatusResponse,
    SessionsResponse,
)
from app.services import deployment_lookup

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/monitoring", tags=["monitoring"])


def _metrics_collector(request: Request):
    collector = getattr(request.app.state, "metrics_collector", None)
    if collector is None:
        from app.services.agentcore_metrics import AgentCoreMetricsCollector

        collector = AgentCoreMetricsCollector()
        request.app.state.metrics_collector = collector
    return collector


def _logs_client(request: Request):
    client = getattr(request.app.state, "agentcore_logs", None)
    if client is None:
        from app.services.agentcore_logs import AgentCoreLogsClient

        client = AgentCoreLogsClient()
        request.app.state.agentcore_logs = client
    return client


def _status_client(request: Request):
    client = getattr(request.app.state, "agentcore_status", None)
    if client is None:
        from app.services.agentcore_runtime_status import (
            AgentCoreRuntimeStatusClient,
        )

        client = AgentCoreRuntimeStatusClient()
        request.app.state.agentcore_status = client
    return client


@router.get("/deployments", response_model=list[DeploymentSummary])
async def list_deployments(
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[dict, Depends(get_current_user)],
    limit: int = Query(100, ge=1, le=500),
):
    """List deployments the caller can monitor (owner or admin)."""
    rows = await deployment_lookup.list_user_deployments(
        session, user_id=user["id"], role_level=user["role_level"], limit=limit
    )
    return [
        DeploymentSummary(
            id=d.id,
            workspace_id=d.workspace_id,
            user_id=d.user_id,
            status=d.status,
            runtime_id=d.runtime_id,
            endpoint_id=d.agentcore_resources.get("endpoint_id"),
            has_runtime=bool(d.runtime_id),
            workspace_name=d.workspace_name,
            proposal_id=d.proposal_id,
            system_type=d.system_type,
            started_at=d.started_at,
        )
        for d in rows
    ]


@router.get("/{deployment_id}/metrics", response_model=MetricsResponse)
async def get_metrics(
    deployment_id: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[dict, Depends(get_current_user)],
    period_minutes: int = Query(60, ge=5, le=1440),
):
    """Live runtime + gateway metrics from CloudWatch."""
    dep = await deployment_lookup.get_deployment(session, deployment_id)
    if dep is None:
        raise HTTPException(status_code=404, detail="deployment not found")
    deployment_lookup.assert_can_view(dep, user["id"], user["role_level"])

    if not dep.runtime_name:
        return MetricsResponse(
            deployment_id=deployment_id,
            runtime_id=None,
            period_minutes=period_minutes,
            available=False,
            reason="runtime not yet provisioned",
        )

    collector = _metrics_collector(request)
    # CloudWatch dimension value is the runtime name (not the rt-xxx ID),
    # with endpoint suffix. endpoint_id in our DB is the endpoint name
    # we picked in create_agent_runtime_endpoint; defaults to "DEFAULT".
    endpoint_name = dep.agentcore_resources.get("endpoint_id") or "DEFAULT"
    data = await collector.collect(
        runtime_name=dep.runtime_name,
        endpoint_name=endpoint_name,
        period_minutes=period_minutes,
        gateway_arn=dep.agentcore_resources.get("gateway_arn"),
    )
    return MetricsResponse(
        deployment_id=deployment_id,
        runtime_id=dep.runtime_id,
        period_minutes=period_minutes,
        collected_at=data.get("collected_at"),
        runtime=data.get("runtime", {}),
        gateway=data.get("gateway", {}),
        health_score=data.get("health_score", {}),
        ever_invoked=data.get("ever_invoked", False),
        collector_failed=data.get("collector_failed", False),
    )


@router.get("/{deployment_id}/logs", response_model=LogsResponse)
async def get_logs(
    deployment_id: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[dict, Depends(get_current_user)],
    since_minutes: int = Query(60, ge=5, le=1440),
    limit: int = Query(100, ge=1, le=500),
    filter_pattern: str | None = Query(
        None,
        max_length=256,
        description=(
            "CloudWatch filter pattern — capped at 256 chars to prevent "
            "expensive patterns from burning the shared CloudWatch rate "
            "limit for the task"
        ),
    ),
    next_token: str | None = Query(None, max_length=2048),
):
    """Tail CloudWatch log events for the agent runtime."""
    dep = await deployment_lookup.get_deployment(session, deployment_id)
    if dep is None:
        raise HTTPException(status_code=404, detail="deployment not found")
    deployment_lookup.assert_can_view(dep, user["id"], user["role_level"])

    if not dep.runtime_id:
        return LogsResponse(
            deployment_id=deployment_id,
            runtime_id=None,
            available=False,
            reason="runtime not yet provisioned",
        )

    logs = _logs_client(request)
    endpoint_name = dep.agentcore_resources.get("endpoint_id") or "DEFAULT"
    result = await logs.tail_events(
        runtime_name=dep.runtime_name,
        endpoint_name=endpoint_name,
        since_minutes=since_minutes,
        limit=limit,
        filter_pattern=filter_pattern,
        next_token=next_token,
    )
    return LogsResponse(
        deployment_id=deployment_id,
        runtime_id=dep.runtime_id,
        events=result.get("events", []),
        next_token=result.get("next_token"),
    )


@router.get("/{deployment_id}/runtime-status", response_model=RuntimeStatusResponse)
async def get_runtime_status(
    deployment_id: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[dict, Depends(get_current_user)],
):
    """Live status from bedrock-agentcore-control:GetAgentRuntime."""
    dep = await deployment_lookup.get_deployment(session, deployment_id)
    if dep is None:
        raise HTTPException(status_code=404, detail="deployment not found")
    deployment_lookup.assert_can_view(dep, user["id"], user["role_level"])

    if not dep.runtime_id:
        return RuntimeStatusResponse(
            deployment_id=deployment_id,
            runtime_id=None,
            status="NOT_DEPLOYED",
            failure_reason=(
                dep.agentcore_resources.get("error")
                if isinstance(dep.agentcore_resources, dict)
                else None
            ),
        )

    status_client = _status_client(request)
    data = await status_client.get_runtime_status(
        runtime_id=dep.runtime_id,
        endpoint_id=dep.agentcore_resources.get("endpoint_id"),
    )
    return RuntimeStatusResponse(
        deployment_id=deployment_id,
        runtime_id=dep.runtime_id,
        status=data.get("status", "UNKNOWN"),
        endpoint_status=data.get("endpoint_status"),
        last_updated_at=data.get("last_updated_at"),
        failure_reason=data.get("failure_reason"),
        runtime_arn=data.get("runtime_arn") or dep.runtime_arn,
        endpoint_arn=data.get("endpoint_arn") or dep.endpoint_arn,
        runtime_version=data.get("runtime_version"),
    )


@router.get("/{deployment_id}/sessions", response_model=SessionsResponse)
async def list_sessions(
    deployment_id: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[dict, Depends(get_current_user)],
    limit: int = Query(50, ge=1, le=200),
):
    """List recent runtime sessions (one per CloudWatch log stream)."""
    dep = await deployment_lookup.get_deployment(session, deployment_id)
    if dep is None:
        raise HTTPException(status_code=404, detail="deployment not found")
    deployment_lookup.assert_can_view(dep, user["id"], user["role_level"])

    if not dep.runtime_id:
        return SessionsResponse(
            deployment_id=deployment_id,
            runtime_id=None,
            available=False,
            reason="runtime not yet provisioned",
        )

    logs = _logs_client(request)
    endpoint_name = dep.agentcore_resources.get("endpoint_id") or "DEFAULT"
    sessions = await logs.list_sessions(
        runtime_name=dep.runtime_name,
        endpoint_name=endpoint_name,
        limit=limit,
    )
    return SessionsResponse(
        deployment_id=deployment_id,
        runtime_id=dep.runtime_id,
        sessions=sessions,
    )
