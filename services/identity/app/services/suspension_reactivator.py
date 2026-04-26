"""Background task to auto-reactivate users whose suspension has expired."""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

logger = logging.getLogger(__name__)


async def reactivate_expired_suspensions(session: AsyncSession) -> int:
    """Reactivate users whose suspension_expires_at has passed. Returns count."""
    result = await session.execute(
        text(
            "UPDATE identity.users"
            " SET status = 'active', suspended_by = NULL, suspended_at = NULL,"
            "     suspension_expires_at = NULL, updated_at = NOW()"
            " WHERE status = 'suspended'"
            "   AND suspension_expires_at IS NOT NULL"
            "   AND suspension_expires_at <= NOW()"
            " RETURNING id"
        )
    )
    count = result.rowcount
    if count > 0:
        await session.commit()
        logger.info("Auto-reactivated %d expired suspension(s)", count)
    return count


async def run_reactivation_loop(session_factory: async_sessionmaker, interval: int = 60):
    """Periodically check for expired suspensions and reactivate."""
    while True:
        try:
            async with session_factory() as session:
                await session.execute(text("SET search_path TO identity, public"))
                await reactivate_expired_suspensions(session)
        except Exception:
            logger.warning("Suspension reactivation check failed", exc_info=True)
        await asyncio.sleep(interval)
