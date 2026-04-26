"""Metrics routes."""
from fastapi import APIRouter, Depends, Request
from app.dependencies import get_current_user
from app.schemas.metrics import MetricIngest, HealthScoreResponse
from app.services import metric_aggregator

router = APIRouter(prefix="/metrics", tags=["metrics"])

@router.post("/ingest", status_code=201)
async def ingest_metric(
    body: MetricIngest,
    request: Request,
    user: dict = Depends(get_current_user),
):
    entry = metric_aggregator.ingest(
        request.app.state.metrics, body.deployment_id, body.metric_name, body.value,
        user_id=user["id"],
    )
    return entry

@router.get("/{deployment_id}")
async def get_metrics(
    deployment_id: str,
    request: Request,
    user: dict = Depends(get_current_user),
):
    return metric_aggregator.get_metrics(
        request.app.state.metrics, deployment_id,
        user_id=user["id"], role_level=user["role_level"],
    )

@router.get("/{deployment_id}/health-score", response_model=HealthScoreResponse)
async def get_health_score(
    deployment_id: str,
    request: Request,
    user: dict = Depends(get_current_user),
):
    return metric_aggregator.get_health_score(
        request.app.state.metrics, deployment_id,
        user_id=user["id"], role_level=user["role_level"],
    )
