"""Connection management with pooling for all data stores.

``DatabaseManager`` is a singleton responsible for creating, holding, and
tearing down connections to PostgreSQL (via SQLAlchemy async), Redis, DynamoDB,
and S3 (via aioboto3).
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Self

import aioboto3
import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from .config import DatabaseConfig

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Singleton that owns every database connection pool.

    Usage::

        config = DatabaseConfig()
        db = DatabaseManager(config)
        await db.initialize()

        async with db.pg_session(schema="agents") as session:
            result = await session.execute(text("SELECT 1"))

        await db.shutdown()
    """

    _instance: DatabaseManager | None = None

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    def __new__(cls, config: DatabaseConfig | None = None) -> Self:  # type: ignore[override]
        if cls._instance is None:
            if config is None:
                raise RuntimeError(
                    "DatabaseManager must be created with a DatabaseConfig on first call"
                )
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self, config: DatabaseConfig | None = None) -> None:
        if self._initialized:
            return
        if config is None:
            raise RuntimeError("DatabaseConfig is required for initial construction")
        self._config = config
        self._pg_engine: AsyncEngine | None = None
        self._session_factory: async_sessionmaker[AsyncSession] | None = None
        self._redis: aioredis.Redis | None = None
        self._boto_session: aioboto3.Session | None = None
        self._initialized = True

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def initialize(self) -> None:
        """Create connection pools for every data store."""
        logger.info("Initializing database connections (env=%s)", self._config.env.value)

        # --- PostgreSQL / Aurora via asyncpg ---
        self._pg_engine = create_async_engine(
            self._config.pg_dsn,
            pool_size=self._config.postgres.pool_size,
            max_overflow=self._config.postgres.max_overflow,
            pool_timeout=self._config.postgres.pool_timeout,
            pool_recycle=self._config.postgres.pool_recycle,
            echo=self._config.postgres.echo,
        )
        self._session_factory = async_sessionmaker(
            bind=self._pg_engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

        # --- Redis ---
        self._redis = aioredis.from_url(
            self._config.redis.url,
            max_connections=self._config.redis.max_connections,
            decode_responses=self._config.redis.decode_responses,
            socket_timeout=self._config.redis.socket_timeout,
            socket_connect_timeout=self._config.redis.socket_connect_timeout,
        )

        # --- aioboto3 (shared session for DynamoDB + S3) ---
        self._boto_session = aioboto3.Session(
            region_name=self._config.dynamodb.region,
        )

        logger.info("All database connections initialized")

    async def shutdown(self) -> None:
        """Gracefully close all connection pools."""
        logger.info("Shutting down database connections")

        if self._pg_engine is not None:
            await self._pg_engine.dispose()
            self._pg_engine = None
            self._session_factory = None
            logger.debug("PostgreSQL engine disposed")

        if self._redis is not None:
            await self._redis.aclose()
            self._redis = None
            logger.debug("Redis connection closed")

        # aioboto3 sessions are lightweight -- nothing to close explicitly,
        # but we clear the reference.
        self._boto_session = None

        logger.info("All database connections shut down")

    # ------------------------------------------------------------------
    # PostgreSQL
    # ------------------------------------------------------------------

    @asynccontextmanager
    async def pg_session(self, schema: str = "public") -> AsyncIterator[AsyncSession]:
        """Yield an ``AsyncSession`` with the PostgreSQL ``search_path`` set.

        The session is automatically committed on success and rolled back on
        exception.  Callers using :class:`UnitOfWork` may prefer manual
        transaction control.

        Args:
            schema: PostgreSQL schema to set as search_path.  Must be one of
                the schemas listed in ``DatabaseConfig.pg_schemas`` or
                ``"public"``.
        """
        if self._session_factory is None:
            raise RuntimeError("DatabaseManager has not been initialized")

        async with self._session_factory() as session:
            # Set search_path so unqualified table names resolve to the
            # service-owned schema (mirrors Alembic env.py behaviour from
            # 24-schema-migration-strategy.md).
            await session.execute(
                text(f"SET search_path TO {schema}, public")
            )
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    # ------------------------------------------------------------------
    # Redis
    # ------------------------------------------------------------------

    def redis(self) -> aioredis.Redis:
        """Return the shared Redis client."""
        if self._redis is None:
            raise RuntimeError("DatabaseManager has not been initialized")
        return self._redis

    # ------------------------------------------------------------------
    # DynamoDB
    # ------------------------------------------------------------------

    @asynccontextmanager
    async def dynamo_table(self, name: str) -> AsyncIterator[Any]:
        """Yield a DynamoDB ``Table`` resource for *name*.

        The table name is automatically prefixed with the configured
        ``table_prefix``.
        """
        if self._boto_session is None:
            raise RuntimeError("DatabaseManager has not been initialized")

        full_name = f"{self._config.dynamodb.table_prefix}-{name}"
        kwargs: dict[str, Any] = {"region_name": self._config.dynamodb.region}
        if self._config.dynamodb.endpoint_url:
            kwargs["endpoint_url"] = self._config.dynamodb.endpoint_url

        async with self._boto_session.resource("dynamodb", **kwargs) as dynamo:
            table = await dynamo.Table(full_name)
            yield table

    # ------------------------------------------------------------------
    # S3
    # ------------------------------------------------------------------

    @asynccontextmanager
    async def s3_client(self) -> AsyncIterator[Any]:
        """Yield an S3 client from the shared boto3 session."""
        if self._boto_session is None:
            raise RuntimeError("DatabaseManager has not been initialized")

        kwargs: dict[str, Any] = {"region_name": self._config.s3.region}
        if self._config.s3.endpoint_url:
            kwargs["endpoint_url"] = self._config.s3.endpoint_url

        async with self._boto_session.client("s3", **kwargs) as client:
            yield client

    # ------------------------------------------------------------------
    # Health check
    # ------------------------------------------------------------------

    async def health_check(self) -> dict[str, bool]:
        """Ping every data store and return a mapping of store -> healthy.

        Returns:
            ``{"postgres": True, "redis": True, "dynamodb": True, "s3": True}``
            with ``False`` for any store that failed its health probe.
        """
        results: dict[str, bool] = {}

        # PostgreSQL
        try:
            async with self.pg_session() as session:
                await session.execute(text("SELECT 1"))
            results["postgres"] = True
        except Exception:
            logger.exception("PostgreSQL health check failed")
            results["postgres"] = False

        # Redis
        try:
            pong = await self.redis().ping()
            results["redis"] = bool(pong)
        except Exception:
            logger.exception("Redis health check failed")
            results["redis"] = False

        # DynamoDB
        try:
            if self._boto_session is None:
                raise RuntimeError("Not initialized")
            kwargs: dict[str, Any] = {"region_name": self._config.dynamodb.region}
            if self._config.dynamodb.endpoint_url:
                kwargs["endpoint_url"] = self._config.dynamodb.endpoint_url
            async with self._boto_session.client("dynamodb", **kwargs) as client:
                await client.list_tables(Limit=1)
            results["dynamodb"] = True
        except Exception:
            logger.exception("DynamoDB health check failed")
            results["dynamodb"] = False

        # S3
        try:
            async with self.s3_client() as client:
                await client.list_buckets()
            results["s3"] = True
        except Exception:
            logger.exception("S3 health check failed")
            results["s3"] = False

        return results

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @classmethod
    def reset(cls) -> None:
        """Reset the singleton -- **only for testing**."""
        cls._instance = None
