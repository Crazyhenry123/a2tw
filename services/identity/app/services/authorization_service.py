"""Authorization engine with Redis-cached permission checks."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
import redis.asyncio as aioredis

logger = logging.getLogger(__name__)


@dataclass
class AuthzResult:
    allowed: bool
    reason: str
    stale: bool = False


class AuthorizationService:
    """Redis-cached authorization with version-based invalidation.

    Target latency: <5ms from cache, <50ms from database.
    """

    def __init__(self, session: AsyncSession, redis_client: aioredis.Redis) -> None:
        self.session = session
        self.redis = redis_client

    async def authorize(
        self, user_id: str, resource: str, action: str
    ) -> AuthzResult:
        """Check if user is authorized for resource:action."""
        # Version-based cache key
        version = await self.redis.get(f"a2tw:perm_version:{user_id}") or "0"
        cache_key = f"a2tw:perm:check:{user_id}:v{version}:{resource}:{action}"

        # Step 1: Check Redis cache
        cached = await self.redis.get(cache_key)
        if cached is not None:
            return AuthzResult(allowed=(cached == "1"), reason="cached")

        # Step 2: Cache miss -- resolve from database
        result = await self.session.execute(
            text(
                "SELECT u.id, u.status, u.department,"
                " r.level as role_level, r.permissions"
                " FROM identity.users u"
                " JOIN identity.roles r ON u.role_id = r.id"
                " WHERE u.id = :uid"
            ),
            {"uid": user_id},
        )
        row = result.mappings().first()

        if not row:
            return AuthzResult(allowed=False, reason="user_not_found")

        if row["status"] != "active":
            return AuthzResult(allowed=False, reason="user_inactive")

        role_level = row["role_level"]
        permissions = row["permissions"]

        # Superadmin: allow all
        if role_level == 0:
            await self._cache_result(cache_key, True)
            return AuthzResult(allowed=True, reason="superadmin")

        # All other roles (including dept_admin): check explicit permissions
        perm_string = f"{resource}:{action}"
        wildcard = f"{resource}:*"
        global_wildcard = "*:*"
        allowed = (
            perm_string in permissions
            or wildcard in permissions
            or global_wildcard in permissions
        )

        await self._cache_result(cache_key, allowed)
        return AuthzResult(
            allowed=allowed,
            reason="permission_granted" if allowed else "permission_denied",
        )

    async def _cache_result(self, key: str, allowed: bool) -> None:
        try:
            await self.redis.setex(key, 60, "1" if allowed else "0")
        except Exception:
            logger.warning("Failed to cache permission result", exc_info=True)

    async def invalidate_permissions(self, user_id: str) -> None:
        """Invalidate all cached permissions by incrementing version counter."""
        await self.redis.incr(f"a2tw:perm_version:{user_id}")
