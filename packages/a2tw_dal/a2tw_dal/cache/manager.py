"""Redis cache management layer.

Provides ``CacheManager`` -- a thin, typed wrapper around ``redis.asyncio``
that handles JSON serialization, pattern-based invalidation, sliding-window
rate limiting, and a simple circuit-breaker state machine.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any

import redis.asyncio as aioredis

logger = logging.getLogger(__name__)


class CacheManager:
    """High-level Redis cache operations.

    All values are stored as JSON strings.  Callers pass/receive plain Python
    objects; serialization is handled internally.

    Args:
        redis_client: An initialised ``redis.asyncio.Redis`` instance.
    """

    def __init__(self, redis_client: aioredis.Redis) -> None:
        self._redis = redis_client

    # ------------------------------------------------------------------
    # Basic get / set / delete
    # ------------------------------------------------------------------

    async def get(self, key: str) -> Any | None:
        """Fetch and JSON-deserialize a cached value.

        Returns ``None`` on cache miss.
        """
        raw = await self._redis.get(key)
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            logger.warning("Corrupt cache entry for key %s -- deleting", key)
            await self._redis.delete(key)
            return None

    async def set(self, key: str, value: Any, ttl: int = 60) -> None:
        """JSON-serialize *value* and store it with the given *ttl* (seconds)."""
        serialized = json.dumps(value, default=str)
        await self._redis.set(key, serialized, ex=ttl)

    async def delete(self, key: str) -> None:
        """Delete a single cache entry."""
        await self._redis.delete(key)

    async def delete_pattern(self, pattern: str) -> int:
        """Delete all keys matching a glob *pattern* (using SCAN).

        Returns the number of keys deleted.

        .. warning::
            SCAN is O(N) in the total keyspace.  Use specific key deletion
            wherever possible; reserve this for bulk invalidation.
        """
        deleted = 0
        async for key in self._redis.scan_iter(match=pattern, count=200):
            await self._redis.delete(key)
            deleted += 1
        if deleted:
            logger.info("Deleted %d keys matching pattern %r", deleted, pattern)
        return deleted

    # ------------------------------------------------------------------
    # Atomic increment
    # ------------------------------------------------------------------

    async def increment(self, key: str, amount: int = 1) -> int:
        """Atomically increment a counter and return the new value."""
        return await self._redis.incrby(key, amount)

    # ------------------------------------------------------------------
    # Sliding-window rate limiter
    # ------------------------------------------------------------------

    async def rate_limit_check(
        self,
        key: str,
        limit: int,
        window_seconds: int,
    ) -> bool:
        """Check whether the caller is within the rate limit.

        Uses a Redis sorted-set sliding window:

        1. Remove entries older than ``now - window_seconds``.
        2. Count remaining entries.
        3. If below *limit*, add the current timestamp and return ``True``.
        4. Otherwise return ``False`` (rate-limited).

        Args:
            key: Unique identifier for the rate-limit bucket (e.g.
                ``rate:{user_id}:{endpoint}``).
            limit: Maximum number of requests allowed in the window.
            window_seconds: Length of the sliding window in seconds.

        Returns:
            ``True`` if the request is allowed, ``False`` if rate-limited.
        """
        now = time.time()
        window_start = now - window_seconds

        pipe = self._redis.pipeline(transaction=True)
        pipe.zremrangebyscore(key, 0, window_start)
        pipe.zcard(key)
        pipe.zadd(key, {str(now): now})
        pipe.expire(key, window_seconds)
        results = await pipe.execute()

        current_count: int = results[1]
        if current_count >= limit:
            # Remove the entry we optimistically added.
            await self._redis.zrem(key, str(now))
            return False
        return True

    # ------------------------------------------------------------------
    # Circuit breaker (simple state machine in Redis)
    # ------------------------------------------------------------------

    _CB_PREFIX = "circuit_breaker"

    async def circuit_breaker_state(self, service: str) -> str:
        """Return the current state of the circuit breaker for *service*.

        Possible return values: ``"closed"`` (healthy), ``"open"`` (tripped),
        or ``"half-open"`` (recovery window reached, probe allowed).
        """
        state_key = f"{self._CB_PREFIX}:{service}:state"
        trip_key = f"{self._CB_PREFIX}:{service}:tripped_at"
        recovery_key = f"{self._CB_PREFIX}:{service}:recovery_secs"

        state = await self._redis.get(state_key)
        if state is None or state == "closed":
            return "closed"

        if state == "open":
            tripped_at = await self._redis.get(trip_key)
            recovery_secs = await self._redis.get(recovery_key)
            if tripped_at is not None and recovery_secs is not None:
                elapsed = time.time() - float(tripped_at)
                if elapsed >= float(recovery_secs):
                    return "half-open"
            return "open"

        return str(state)

    async def circuit_breaker_trip(
        self,
        service: str,
        recovery_seconds: int = 30,
    ) -> None:
        """Trip (open) the circuit breaker for *service*.

        The breaker will transition to ``half-open`` after *recovery_seconds*.

        Args:
            service: Logical service name (e.g. ``"agent-service"``).
            recovery_seconds: Time before the breaker enters half-open.
        """
        state_key = f"{self._CB_PREFIX}:{service}:state"
        trip_key = f"{self._CB_PREFIX}:{service}:tripped_at"
        recovery_key = f"{self._CB_PREFIX}:{service}:recovery_secs"
        ttl = recovery_seconds * 3  # keys auto-expire well after recovery

        pipe = self._redis.pipeline(transaction=True)
        pipe.set(state_key, "open", ex=ttl)
        pipe.set(trip_key, str(time.time()), ex=ttl)
        pipe.set(recovery_key, str(recovery_seconds), ex=ttl)
        await pipe.execute()

        logger.warning(
            "Circuit breaker TRIPPED for service=%s (recovery=%ds)",
            service,
            recovery_seconds,
        )

    async def circuit_breaker_close(self, service: str) -> None:
        """Reset the circuit breaker to *closed* for *service*."""
        state_key = f"{self._CB_PREFIX}:{service}:state"
        trip_key = f"{self._CB_PREFIX}:{service}:tripped_at"
        recovery_key = f"{self._CB_PREFIX}:{service}:recovery_secs"

        await self._redis.delete(state_key, trip_key, recovery_key)
        logger.info("Circuit breaker CLOSED for service=%s", service)
