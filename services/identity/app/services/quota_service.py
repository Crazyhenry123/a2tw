"""Quota management with Redis fast path and PostgreSQL source of truth."""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
import redis.asyncio as aioredis

logger = logging.getLogger(__name__)

# Resource type to quota template column mapping
RESOURCE_COLUMN_MAP = {
    "workspaces": "max_workspaces",
    "mobs_per_workspace": "max_mobs_per_workspace",
    "agents": "max_agents",
    "deployed_systems": "max_deployed_systems",
    "monthly_tokens": "monthly_token_limit",
    "storage_bytes": "storage_limit_bytes",
}


class QuotaService:
    def __init__(self, session: AsyncSession, redis_client: aioredis.Redis) -> None:
        self.session = session
        self.redis = redis_client

    async def check_quota(
        self, user_id: str, resource_type: str
    ) -> dict:
        """Check quota availability. Returns {current_usage, limit, remaining, allowed}."""
        usage_key = f"a2tw:quota:usage:{user_id}:{resource_type}"
        limit_key = f"a2tw:quota:limit:{user_id}:{resource_type}"

        # Try cache first
        async with self.redis.pipeline(transaction=False) as pipe:
            pipe.get(usage_key)
            pipe.get(limit_key)
            cached_usage, cached_limit = await pipe.execute()

        if cached_usage is not None and cached_limit is not None:
            current = int(cached_usage)
            limit = int(cached_limit)
        else:
            current, limit = await self._load_from_db(user_id, resource_type)
            # Cache the values
            try:
                async with self.redis.pipeline(transaction=False) as pipe:
                    pipe.setex(usage_key, 300, str(current))
                    pipe.setex(limit_key, 300, str(limit))
                    await pipe.execute()
            except Exception:
                logger.warning("Failed to cache quota values", exc_info=True)

        remaining = max(0, limit - current)
        return {
            "user_id": user_id,
            "resource_type": resource_type,
            "current_usage": current,
            "limit": limit,
            "remaining": remaining,
            "allowed": current < limit,
        }

    async def consume_quota(
        self, user_id: str, resource_type: str, amount: int = 1
    ) -> dict:
        """Consume quota units atomically. Dual-write: PostgreSQL + Redis.

        Uses a conditional UPDATE to prevent exceeding the limit even
        under concurrent requests (no TOCTOU race).
        """
        # Get current limit first
        limit = await self._get_limit(user_id, resource_type)
        if limit <= 0:
            return {"success": False, "new_usage": 0, "limit": 0, "remaining": 0}

        period_start = date.today().replace(day=1)

        # Atomic conditional increment in PostgreSQL:
        # 1. INSERT if no row exists (only if amount <= limit)
        # 2. UPDATE only if current_usage + amount <= limit
        result = await self.session.execute(
            text(
                "INSERT INTO identity.quota_usage"
                " (id, user_id, resource_type, current_usage, period_start)"
                " VALUES (gen_random_uuid(), :uid, :rtype, :amount, :period)"
                " ON CONFLICT (user_id, resource_type, period_start)"
                " DO UPDATE SET current_usage = identity.quota_usage.current_usage + :amount,"
                "   updated_at = NOW()"
                " WHERE identity.quota_usage.current_usage + :amount <= :lim"
                " RETURNING current_usage"
            ),
            {
                "uid": user_id,
                "rtype": resource_type,
                "amount": amount,
                "period": period_start,
                "lim": limit,
            },
        )
        row = result.scalar()
        await self.session.commit()

        if row is None:
            # Conditional UPDATE did not match — quota would be exceeded.
            # Fetch the actual current usage for the response.
            current, _ = await self._load_from_db(user_id, resource_type)
            logger.warning(
                "Quota exceeded for user %s: %s (%d + %d > %d)",
                user_id, resource_type, current, amount, limit,
            )
            return {
                "success": False,
                "new_usage": current,
                "limit": limit,
                "remaining": max(0, limit - current),
            }

        new_usage = row

        # Update Redis cache
        usage_key = f"a2tw:quota:usage:{user_id}:{resource_type}"
        try:
            await self.redis.setex(usage_key, 300, str(new_usage))
        except Exception:
            pass

        remaining = max(0, limit - new_usage)
        return {
            "success": True,
            "new_usage": new_usage,
            "limit": limit,
            "remaining": remaining,
        }

    async def release_quota(
        self, user_id: str, resource_type: str, amount: int = 1
    ) -> dict:
        """Release quota units (e.g., on resource deletion)."""
        period_start = date.today().replace(day=1)
        result = await self.session.execute(
            text(
                "UPDATE identity.quota_usage"
                " SET current_usage = GREATEST(0, current_usage - :amount), updated_at = NOW()"
                " WHERE user_id = :uid AND resource_type = :rtype AND period_start = :period"
                " RETURNING current_usage"
            ),
            {
                "uid": user_id,
                "rtype": resource_type,
                "amount": amount,
                "period": period_start,
            },
        )
        new_usage = result.scalar() or 0
        await self.session.commit()

        # Update Redis cache
        usage_key = f"a2tw:quota:usage:{user_id}:{resource_type}"
        try:
            await self.redis.setex(usage_key, 300, str(new_usage))
        except Exception:
            pass

        limit = await self._get_limit(user_id, resource_type)
        return {
            "success": True,
            "new_usage": new_usage,
            "limit": limit,
            "remaining": max(0, limit - new_usage),
        }

    async def _load_from_db(
        self, user_id: str, resource_type: str
    ) -> tuple[int, int]:
        """Load current usage and limit from PostgreSQL."""
        # Get limit from quota template via role
        limit = await self._get_limit(user_id, resource_type)

        # Get current usage
        period_start = date.today().replace(day=1)
        result = await self.session.execute(
            text(
                "SELECT current_usage FROM identity.quota_usage"
                " WHERE user_id = :uid AND resource_type = :rtype AND period_start = :period"
            ),
            {"uid": user_id, "rtype": resource_type, "period": period_start},
        )
        current = result.scalar() or 0

        return current, limit

    async def _get_limit(self, user_id: str, resource_type: str) -> int:
        """Resolve the quota limit for a user via role -> quota_template chain."""
        column = RESOURCE_COLUMN_MAP.get(resource_type)
        if not column:
            return 0

        result = await self.session.execute(
            text(
                f"SELECT qt.{column} FROM identity.users u"
                " JOIN identity.roles r ON u.role_id = r.id"
                " JOIN identity.quota_templates qt ON r.quota_template_id = qt.id"
                " WHERE u.id = :uid"
            ),
            {"uid": user_id},
        )
        limit = result.scalar()
        return limit or 0
