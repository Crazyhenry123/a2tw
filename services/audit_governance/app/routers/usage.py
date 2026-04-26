"""Usage analytics routes."""
from fastapi import APIRouter, Depends
from app.dependencies import get_current_user
from app.services.usage_analytics import get_usage_by_department

router = APIRouter(prefix="/usage", tags=["usage"])

@router.get("/analytics")
async def usage_analytics(
    user: dict = Depends(get_current_user),
):
    return get_usage_by_department()
