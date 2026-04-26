"""Deployment operations routes — emergency stop with AgentCore integration."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.dependencies import get_session, get_current_user
from app.schemas.deployments import DeploymentResponse
from app.services.build_orchestrator import emergency_stop

router = APIRouter(prefix="/deployments", tags=["operations"])


@router.post("/{deployment_id}/emergency-stop", response_model=DeploymentResponse)
async def stop_deployment(
    deployment_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    result = await emergency_stop(
        session=session,
        deployment_id=deployment_id,
        region=settings.bedrock_region,
        endpoint_url=settings.agentcore_endpoint_url or None,
    )
    if not result:
        raise HTTPException(status_code=404, detail="Deployment not found")
    return result
