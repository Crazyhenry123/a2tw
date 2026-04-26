"""Internal endpoints for service-to-service calls (no auth required)."""

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
import redis.asyncio as aioredis

from app.dependencies import get_session, get_redis
from app.schemas.quota import (
    QuotaCheckRequest,
    QuotaCheckResult,
    QuotaConsumeRequest,
    QuotaConsumeResult,
)
from app.services.authorization_service import AuthorizationService
from app.services.quota_service import QuotaService

router = APIRouter(prefix="/internal", tags=["internal"])


class AuthorizeRequest:
    """Inline model to avoid circular import."""

    def __init__(self, user_id: str, resource: str, action: str):
        self.user_id = user_id
        self.resource = resource
        self.action = action


from pydantic import BaseModel


class AuthzRequest(BaseModel):
    user_id: str
    resource: str
    action: str


@router.post("/authorize")
async def authorize(
    body: AuthzRequest,
    session: AsyncSession = Depends(get_session),
    redis_client: aioredis.Redis = Depends(get_redis),
):
    """Check if user is authorized for resource:action."""
    svc = AuthorizationService(session, redis_client)
    result = await svc.authorize(body.user_id, body.resource, body.action)
    return {"allowed": result.allowed, "reason": result.reason}


@router.post("/quota/check", response_model=QuotaCheckResult)
async def check_quota(
    body: QuotaCheckRequest,
    session: AsyncSession = Depends(get_session),
    redis_client: aioredis.Redis = Depends(get_redis),
):
    """Check quota availability for a user."""
    svc = QuotaService(session, redis_client)
    return await svc.check_quota(body.user_id, body.resource_type)


@router.post("/quota/consume", response_model=QuotaConsumeResult)
async def consume_quota(
    body: QuotaConsumeRequest,
    session: AsyncSession = Depends(get_session),
    redis_client: aioredis.Redis = Depends(get_redis),
):
    """Consume quota units for a user."""
    svc = QuotaService(session, redis_client)
    return await svc.consume_quota(body.user_id, body.resource_type, body.amount)


class QuotaReleaseRequest(BaseModel):
    user_id: str
    resource_type: str
    amount: int = 1


@router.post("/quota/release", response_model=QuotaConsumeResult)
async def release_quota(
    body: QuotaReleaseRequest,
    session: AsyncSession = Depends(get_session),
    redis_client: aioredis.Redis = Depends(get_redis),
):
    """Release quota units for a user (e.g., on deletion)."""
    svc = QuotaService(session, redis_client)
    return await svc.release_quota(body.user_id, body.resource_type, body.amount)
