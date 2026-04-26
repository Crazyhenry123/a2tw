"""Unified Data Access Layer for Agent2TheWorld.

This package provides a consistent, production-grade interface to the four data
stores used across the platform:

- **PostgreSQL / Aurora** -- relational data with schema-per-service isolation
- **DynamoDB** -- high-throughput key-value workloads
- **Redis** -- caching, rate limiting, session data, circuit breakers
- **S3** -- object / artifact storage

Architecture notes
------------------
* Each PostgreSQL schema is owned by exactly one service module.  Cross-schema
  references use UUID columns resolved at the application layer -- no
  database-level foreign keys between schemas (see ``24-schema-migration-strategy.md``).
* The ``DatabaseManager`` singleton handles connection pooling and lifecycle for
  all stores.
* ``BaseRepository[T]`` and ``CachedRepository[T]`` provide generic CRUD with
  optional Redis cache-aside.
* ``UnitOfWork`` wraps a SQLAlchemy session in a transactional context manager
  with savepoint support.
* ``CacheManager`` exposes JSON-serialised caching, rate limiting, and circuit
  breaker state via Redis.
* ``DynamoManager`` wraps aioboto3 with table-prefix resolution, batch writes,
  and atomic counters.

Quick start::

    from unified_dal import DatabaseConfig, DatabaseManager

    config = DatabaseConfig()
    db = DatabaseManager(config)
    await db.initialize()

    async with db.pg_session(schema="agents") as session:
        result = await session.execute(text("SELECT 1"))

    await db.shutdown()
"""

from .base import BaseRepository, CachedRepository
from .cache import CacheManager
from .config import DatabaseConfig
from .connection import DatabaseManager
from .dynamo import DynamoManager
from .unit_of_work import UnitOfWork

__all__ = [
    "BaseRepository",
    "CachedRepository",
    "CacheManager",
    "DatabaseConfig",
    "DatabaseManager",
    "DynamoManager",
    "UnitOfWork",
]
