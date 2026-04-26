"""Core Domain Service dependencies."""

from fastapi import Depends, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def get_session(request: Request) -> AsyncSession:
    """Yield a session with search_path across all 4 domain schemas."""
    session = request.app.state.session_factory()
    try:
        await session.execute(
            text("SET search_path TO agents, skills, mobs, workspaces, data_sources, identity, public")
        )
        yield session
    finally:
        await session.close()


async def get_redis(request: Request):
    return request.app.state.redis


async def get_current_user(
    request: Request,
    session: AsyncSession = Depends(get_session),
) -> dict:
    """Dev auth: resolve user from headers, reusing the request session."""
    from a2tw_common.auth import resolve_user_from_headers

    return await resolve_user_from_headers(session, request)


async def require_admin(user: dict = Depends(get_current_user)) -> dict:
    if user["role_level"] > 1:
        raise HTTPException(status_code=403, detail="Admin access required")
    return user
