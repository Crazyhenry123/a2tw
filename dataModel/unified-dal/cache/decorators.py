"""Cache decorators and key-builder helpers.

Provides ``@cached`` for transparent result caching and ``@invalidate_on`` for
event-driven cache invalidation.  Both decorators rely on a ``CacheManager``
instance injected at decoration time or looked up from a well-known location.
"""

from __future__ import annotations

import functools
import logging
from typing import Any, Callable, Concatenate, ParamSpec, TypeVar
from uuid import UUID

from .manager import CacheManager

logger = logging.getLogger(__name__)

P = ParamSpec("P")
R = TypeVar("R")

# ======================================================================
# Key-builder helpers
# ======================================================================


def entity_key(schema: str, table: str, id: UUID | str) -> str:
    """Build a cache key for a domain entity.

    Format: ``entity:{schema}:{table}:{id}``

    Example::

        entity_key("agents", "agents", agent_uuid)
        # => "entity:agents:agents:550e8400-..."
    """
    return f"entity:{schema}:{table}:{id}"


def user_key(user_id: UUID | str, suffix: str) -> str:
    """Build a cache key namespaced to a user.

    Format: ``user:{user_id}:{suffix}``

    Example::

        user_key(user_uuid, "permissions")
        # => "user:550e8400-...:permissions"
    """
    return f"user:{user_id}:{suffix}"


# ======================================================================
# @cached decorator
# ======================================================================


def cached(
    ttl: int = 60,
    key_builder: Callable[..., str] | None = None,
    cache_manager: CacheManager | None = None,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Decorator that caches the return value of an async function in Redis.

    Args:
        ttl: Time-to-live in seconds for the cached entry.
        key_builder: Optional callable ``(*args, **kwargs) -> str`` that
            produces the cache key.  If ``None``, a default key is built from
            the function's qualified name and its positional + keyword
            arguments.
        cache_manager: A ``CacheManager`` instance.  If ``None``, the
            decorated function's first argument (typically ``self``) must
            expose a ``.cache_manager`` attribute.

    Usage::

        @cached(ttl=120, key_builder=lambda self, uid: f"user:{uid}")
        async def get_user(self, uid: UUID) -> User:
            ...
    """

    def decorator(fn: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(fn)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            # Resolve the CacheManager
            cm = cache_manager
            if cm is None and args:
                cm = getattr(args[0], "cache_manager", None)
            if cm is None:
                logger.debug("No CacheManager available -- bypassing cache")
                return await fn(*args, **kwargs)  # type: ignore[misc]

            # Build cache key
            if key_builder is not None:
                cache_key = key_builder(*args, **kwargs)
            else:
                parts = [fn.__module__, fn.__qualname__]
                parts.extend(str(a) for a in args[1:])  # skip self
                parts.extend(f"{k}={v}" for k, v in sorted(kwargs.items()))
                cache_key = ":".join(parts)

            # Attempt cache read
            hit = await cm.get(cache_key)
            if hit is not None:
                logger.debug("@cached HIT %s", cache_key)
                return hit  # type: ignore[return-value]

            # Execute and cache
            result = await fn(*args, **kwargs)  # type: ignore[misc]
            if result is not None:
                await cm.set(cache_key, result, ttl=ttl)
            return result

        return wrapper  # type: ignore[return-value]

    return decorator


# ======================================================================
# @invalidate_on decorator
# ======================================================================

# Module-level registry mapping event types to invalidation callbacks.
_invalidation_registry: dict[str, list[Callable[..., Any]]] = {}


def invalidate_on(
    event_types: list[str],
    key_builder: Callable[..., str] | None = None,
    cache_manager: CacheManager | None = None,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Decorator that invalidates cache entries when specified events fire.

    The decorated function is executed normally.  After it returns, the cache
    key (built from *key_builder* or the function signature) is deleted.

    Additionally, the function is registered in the global invalidation
    registry so that external event handlers can trigger invalidation::

        from unified_dal.cache.decorators import fire_invalidation_event
        await fire_invalidation_event("agent.updated", agent_id=str(agent.id))

    Args:
        event_types: List of event type strings (e.g. ``["agent.updated"]``).
        key_builder: Optional callable to derive the cache key to invalidate.
        cache_manager: Optional ``CacheManager``; same resolution rules as
            :func:`cached`.
    """

    def decorator(fn: Callable[P, R]) -> Callable[P, R]:
        @functools.wraps(fn)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            result = await fn(*args, **kwargs)  # type: ignore[misc]

            # Resolve CacheManager
            cm = cache_manager
            if cm is None and args:
                cm = getattr(args[0], "cache_manager", None)
            if cm is None:
                return result

            # Invalidate
            if key_builder is not None:
                cache_key = key_builder(*args, **kwargs)
                await cm.delete(cache_key)
                logger.debug("@invalidate_on deleted key %s", cache_key)

            return result

        # Register for external event dispatch
        for evt in event_types:
            _invalidation_registry.setdefault(evt, []).append(wrapper)

        return wrapper  # type: ignore[return-value]

    return decorator


async def fire_invalidation_event(
    event_type: str,
    *args: Any,
    **kwargs: Any,
) -> None:
    """Dispatch an invalidation event to all registered handlers.

    Typically called from an EventBridge consumer or domain-event publisher::

        await fire_invalidation_event("agent.updated", agent_id=str(agent.id))
    """
    handlers = _invalidation_registry.get(event_type, [])
    for handler in handlers:
        try:
            await handler(*args, **kwargs)
        except Exception:
            logger.exception(
                "Error firing invalidation for event %s via %s",
                event_type,
                handler.__qualname__,
            )
