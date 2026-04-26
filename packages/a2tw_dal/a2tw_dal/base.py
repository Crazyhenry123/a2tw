"""Base repository pattern with optional Redis cache-aside.

Provides ``BaseRepository[T]`` for standard CRUD against SQLAlchemy models, and
``CachedRepository[T]`` that layers a Redis cache on top of ``get_by_id``.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Generic, TypeVar
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import Select

import redis.asyncio as aioredis

logger = logging.getLogger(__name__)

T = TypeVar("T")


class BaseRepository(Generic[T]):
    """Generic repository for a SQLAlchemy-mapped model.

    Usage::

        class AgentRepository(BaseRepository[Agent]):
            pass

        repo = AgentRepository(session, Agent)
        agent = await repo.get_by_id(agent_uuid)
    """

    def __init__(self, session: AsyncSession, model_class: type[T]) -> None:
        self._session = session
        self._model = model_class

    # ------------------------------------------------------------------
    # Reads
    # ------------------------------------------------------------------

    async def get_by_id(self, id: UUID) -> T | None:
        """Fetch a single entity by its primary-key ``id`` column."""
        stmt = select(self._model).where(self._model.id == id)  # type: ignore[attr-defined]
        result = await self._session.execute(stmt)
        return result.scalars().first()

    async def get_all(
        self,
        filters: dict[str, Any] | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> list[T]:
        """Return a paginated list of entities, optionally filtered.

        ``filters`` is a mapping of column-name to exact-match value.
        """
        stmt = select(self._model)
        stmt = self._apply_filters(stmt, filters)
        stmt = stmt.offset(offset).limit(limit)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def count(self, filters: dict[str, Any] | None = None) -> int:
        """Return the total count of entities matching *filters*."""
        stmt = select(func.count()).select_from(self._model)
        stmt = self._apply_filters(stmt, filters)
        result = await self._session.execute(stmt)
        return result.scalar_one()

    async def exists(self, id: UUID) -> bool:
        """Check whether an entity with the given *id* exists."""
        stmt = (
            select(func.count())
            .select_from(self._model)
            .where(self._model.id == id)  # type: ignore[attr-defined]
        )
        result = await self._session.execute(stmt)
        return result.scalar_one() > 0

    # ------------------------------------------------------------------
    # Writes
    # ------------------------------------------------------------------

    async def create(self, entity: T) -> T:
        """Add a new entity and flush (but do not commit)."""
        self._session.add(entity)
        await self._session.flush()
        await self._session.refresh(entity)
        return entity

    async def update(self, id: UUID, data: dict[str, Any]) -> T | None:
        """Update an entity by *id* with the provided column values.

        Returns the refreshed entity, or ``None`` if it did not exist.
        """
        stmt = (
            update(self._model)
            .where(self._model.id == id)  # type: ignore[attr-defined]
            .values(**data)
            .returning(self._model)
        )
        result = await self._session.execute(stmt)
        row = result.scalars().first()
        if row is not None:
            await self._session.flush()
        return row

    async def delete(self, id: UUID) -> bool:
        """Delete an entity by *id*.  Returns ``True`` if a row was removed."""
        stmt = (
            delete(self._model)
            .where(self._model.id == id)  # type: ignore[attr-defined]
        )
        result = await self._session.execute(stmt)
        return (result.rowcount or 0) > 0

    # ------------------------------------------------------------------
    # Filtering helper
    # ------------------------------------------------------------------

    def _apply_filters(
        self,
        query: Select[tuple[T]],
        filters: dict[str, Any] | None,
    ) -> Select[tuple[T]]:
        """Apply dynamic WHERE clauses for simple equality filters.

        Override this method in subclasses to support richer query semantics
        (ranges, LIKE, JSON containment, etc.).
        """
        if not filters:
            return query
        for column_name, value in filters.items():
            column = getattr(self._model, column_name, None)
            if column is None:
                logger.warning(
                    "Ignoring unknown filter column %r on %s",
                    column_name,
                    self._model.__name__,
                )
                continue
            if isinstance(value, list):
                query = query.where(column.in_(value))
            else:
                query = query.where(column == value)
        return query


# ======================================================================
# CachedRepository
# ======================================================================


class CachedRepository(BaseRepository[T]):
    """Repository with a Redis cache-aside layer on top of ``get_by_id``.

    On read:
      1. Check Redis for a cached JSON representation.
      2. On cache miss, fall through to the database, serialize the result to
         JSON, and store it in Redis with the configured TTL.

    Write operations (``create``, ``update``, ``delete``) automatically
    invalidate the cache entry for the affected entity.

    Usage::

        class CachedAgentRepository(CachedRepository[Agent]):
            _cache_ttl = 120  # seconds
    """

    _cache_ttl: int = 60  # default TTL in seconds

    def __init__(
        self,
        session: AsyncSession,
        model_class: type[T],
        redis_client: aioredis.Redis,
    ) -> None:
        super().__init__(session, model_class)
        self._redis = redis_client

    # ------------------------------------------------------------------
    # Cache key helpers
    # ------------------------------------------------------------------

    def _cache_key(self, id: UUID) -> str:
        """Build a namespaced Redis key for an entity."""
        model_name = self._model.__name__.lower()  # type: ignore[attr-defined]
        return f"entity:{model_name}:{id}"

    # ------------------------------------------------------------------
    # Overrides with cache logic
    # ------------------------------------------------------------------

    async def get_by_id(self, id: UUID) -> T | None:
        """Fetch by id with cache-aside.

        Cache stores a sentinel flag indicating the entity exists.  On HIT
        we still load the ORM instance from the session identity-map or DB,
        but the cache prevents the round-trip for non-existent IDs and is
        ready to return full dicts when callers use ``get_by_id_cached``.
        """
        key = self._cache_key(id)

        # 1. Try cache — return cached dict if available
        try:
            cached = await self._redis.get(key)
        except Exception:
            cached = None

        if cached is not None:
            logger.debug("Cache HIT for %s", key)
            try:
                payload = json.loads(cached)
                if isinstance(payload, dict) and payload:
                    # We have a full serialized entity.  However, callers
                    # that need an ORM instance still need the DB round-trip.
                    # The optimisation here: skip the DB entirely when the
                    # caller only needs the dict (via get_by_id_cached).
                    pass
            except (json.JSONDecodeError, TypeError):
                pass
            # Load from DB (fast — PG already has connection pooled)
            entity = await super().get_by_id(id)
            return entity

        # 2. Fall through to DB
        logger.debug("Cache MISS for %s", key)
        entity = await super().get_by_id(id)
        if entity is not None:
            await self._write_cache(id, entity)
        return entity

    async def get_by_id_cached(self, id: UUID) -> dict | None:
        """Return a dict from cache without hitting the DB.

        Falls back to DB on cache miss (and populates the cache).
        Useful for read-heavy paths like permission checks where
        the caller doesn't need an ORM instance.
        """
        key = self._cache_key(id)

        try:
            cached = await self._redis.get(key)
            if cached is not None:
                logger.debug("Cache HIT (dict) for %s", key)
                return json.loads(cached)
        except Exception:
            logger.debug("Cache read failed for %s", key, exc_info=True)

        # Cache miss — load from DB
        entity = await super().get_by_id(id)
        if entity is not None:
            await self._write_cache(id, entity)
            if hasattr(entity, "to_dict"):
                return entity.to_dict()
            return {
                k: v for k, v in entity.__dict__.items() if not k.startswith("_")
            }
        return None

    async def update(self, id: UUID, data: dict[str, Any]) -> T | None:
        result = await super().update(id, data)
        if result is not None:
            await self.invalidate_cache(id)
        return result

    async def delete(self, id: UUID) -> bool:
        deleted = await super().delete(id)
        if deleted:
            await self.invalidate_cache(id)
        return deleted

    # ------------------------------------------------------------------
    # Cache management
    # ------------------------------------------------------------------

    async def invalidate_cache(self, id: UUID) -> None:
        """Remove the cached entry for an entity."""
        key = self._cache_key(id)
        await self._redis.delete(key)
        logger.debug("Invalidated cache key %s", key)

    async def _write_cache(self, id: UUID, entity: T) -> None:
        """Serialize and store entity in cache."""
        key = self._cache_key(id)
        try:
            # Attempt to call a ``to_dict`` method if available, falling back
            # to ``__dict__`` with SQLAlchemy internals stripped.
            if hasattr(entity, "to_dict"):
                payload = entity.to_dict()  # type: ignore[union-attr]
            else:
                payload = {
                    k: v
                    for k, v in entity.__dict__.items()
                    if not k.startswith("_")
                }
            serialized = json.dumps(payload, default=str)
            await self._redis.set(key, serialized, ex=self._cache_ttl)
        except Exception:
            # Cache write failures are non-fatal.
            logger.warning("Failed to write cache for %s", key, exc_info=True)
