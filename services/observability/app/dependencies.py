"""Observability Service dependencies.

Note: This service uses in-memory/Redis stores for metrics and notifications.
The PG session is only needed for auth lookups against identity schema.
"""

from fastapi import Depends, HTTPException, Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def get_session(request: Request) -> AsyncSession:
    """Yield a session scoped to identity + deployments.

    deployments.deployments is read to resolve deployment_id → runtime_id
    for monitoring routes, and to enforce ownership on non-admin requests.
    """
    session = request.app.state.session_factory()
    try:
        await session.execute(
            text("SET search_path TO deployments, identity, public")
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
