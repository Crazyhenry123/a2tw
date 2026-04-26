"""Authentication routes."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
import redis.asyncio as aioredis

from app.dependencies import get_session, get_redis
from app.schemas.auth import DevLoginRequest, DevLoginResponse
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/dev-login", response_model=DevLoginResponse)
async def dev_login(
    body: DevLoginRequest,
    session: AsyncSession = Depends(get_session),
    redis_client: aioredis.Redis = Depends(get_redis),
):
    """Dev-mode login: creates or finds user, returns user info."""
    svc = AuthService(session, redis_client)
    result = await svc.dev_login(
        email=body.email,
        display_name=body.display_name,
        department=body.department,
        job_title=body.job_title,
    )
    return DevLoginResponse(**result)


@router.post("/logout")
async def logout(
    session_id: str,
    redis_client: aioredis.Redis = Depends(get_redis),
    session: AsyncSession = Depends(get_session),
):
    """Clear session from Redis."""
    svc = AuthService(session, redis_client)
    removed = await svc.logout(session_id)
    return {"success": removed}
