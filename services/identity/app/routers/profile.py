"""User profile routes."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_session
from app.schemas.user import UserUpdate
from app.services.user_service import UserService

router = APIRouter(prefix="/profile", tags=["profile"])


@router.get("")
async def get_profile(user: dict = Depends(get_current_user)):
    """Get current user's profile."""
    return user


@router.patch("")
async def update_profile(
    body: UserUpdate,
    user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Update current user's profile."""
    svc = UserService(session)
    updated = await svc.update_user(user["id"], body.model_dump(exclude_none=True))
    return updated
