"""Resource discovery routes."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_redis, get_session
from app.services.credential_service import CredentialService
from app.services.resource_discovery import ResourceDiscoveryService

router = APIRouter(prefix="/resources", tags=["resources"])


async def _get_discovery_svc(user: dict, redis, session: AsyncSession) -> ResourceDiscoveryService:
    """Create a ResourceDiscoveryService with the user's stored AWS credentials."""
    cred_svc = CredentialService(session)
    user_creds = await cred_svc.get_decrypted_credentials(user["id"])
    return ResourceDiscoveryService(redis, user_credentials=user_creds)


@router.post("/scan", status_code=202)
async def trigger_scan(
    credential_id: str = "",
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
    session: AsyncSession = Depends(get_session),
):
    svc = await _get_discovery_svc(user, redis, session)
    return await svc.trigger_scan(user["id"], credential_id)


@router.get("")
async def get_resources(
    category: str | None = Query(None, description="Filter by category"),
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
    session: AsyncSession = Depends(get_session),
):
    svc = await _get_discovery_svc(user, redis, session)
    result = await svc.get_resources(user["id"])

    if category:
        result["resources"] = [r for r in result.get("resources", []) if r.get("category") == category]

    return result


@router.get("/detail")
async def get_resource_detail(
    resource_type: str = Query(...),
    resource_id: str = Query(...),
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
    session: AsyncSession = Depends(get_session),
):
    """Get detailed information about a specific resource."""
    svc = await _get_discovery_svc(user, redis, session)
    detail = await svc.get_resource_detail(resource_type, resource_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Resource not found or detail not available")
    return detail
