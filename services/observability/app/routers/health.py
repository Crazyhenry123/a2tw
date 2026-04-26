"""Health check endpoints."""
from fastapi import APIRouter, Request
from sqlalchemy import text

router = APIRouter(tags=["health"])

@router.get("/health")
async def health():
    return {"status": "ok"}

@router.get("/ready")
async def ready(request: Request):
    checks = {}
    try:
        async with request.app.state.session_factory() as session:
            await session.execute(text("SELECT 1"))
        checks["postgres"] = True
    except Exception:
        checks["postgres"] = False
    try:
        await request.app.state.redis.ping()
        checks["redis"] = True
    except Exception:
        checks["redis"] = False
    return {"status": "ok" if all(checks.values()) else "degraded", "checks": checks}
