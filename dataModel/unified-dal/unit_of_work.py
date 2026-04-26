"""Unit of Work pattern for transactional consistency.

Wraps a SQLAlchemy ``AsyncSession`` in an async context manager that handles
commit / rollback lifecycle and exposes lazily-initialised repositories.

Usage::

    async with UnitOfWork(db_manager, schema="agents") as uow:
        agent = Agent(id=uuid4(), name="ResearchBot", ...)
        await uow.agents.create(agent)
        await uow.commit()

Nested transactions are supported via savepoints::

    async with UnitOfWork(db_manager, schema="agents") as uow:
        await uow.agents.create(agent_a)
        await uow.commit()

        async with uow.savepoint() as sp:
            await uow.agents.create(agent_b)
            # If this raises, only agent_b is rolled back.
            await sp.commit()
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Any, AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from .connection import DatabaseManager

logger = logging.getLogger(__name__)


class _Savepoint:
    """Thin wrapper around a SQLAlchemy nested transaction (savepoint)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._nested = None

    async def __aenter__(self) -> "_Savepoint":
        self._nested = await self._session.begin_nested()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: Any,
    ) -> bool:
        if exc_type is not None:
            if self._nested is not None:
                await self._nested.rollback()
                logger.debug("Savepoint rolled back due to %s", exc_type.__name__)
            return False  # re-raise
        return False

    async def commit(self) -> None:
        """Commit (release) the savepoint."""
        if self._nested is not None:
            await self._nested.commit()


class UnitOfWork:
    """Async context manager encapsulating a database transaction.

    Attributes:
        session: The underlying ``AsyncSession``.
    """

    def __init__(
        self,
        db_manager: "DatabaseManager",
        *,
        schema: str = "public",
    ) -> None:
        self._db_manager = db_manager
        self._schema = schema
        self.session: AsyncSession | None = None
        self._repositories: dict[str, Any] = {}

    # ------------------------------------------------------------------
    # Context manager protocol
    # ------------------------------------------------------------------

    async def __aenter__(self) -> "UnitOfWork":
        if self._db_manager._session_factory is None:
            raise RuntimeError("DatabaseManager has not been initialized")

        self.session = self._db_manager._session_factory()
        await self.session.execute(
            text(f"SET search_path TO {self._schema}, public")
        )
        logger.debug("UnitOfWork opened (schema=%s)", self._schema)
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: Any,
    ) -> bool:
        if self.session is None:
            return False

        try:
            if exc_type is not None:
                await self.rollback()
                logger.debug(
                    "UnitOfWork rolled back due to %s: %s",
                    exc_type.__name__,
                    exc_val,
                )
            # If the caller already committed, this is a no-op.
        finally:
            await self.session.close()
            self.session = None
            self._repositories.clear()
        return False  # never suppress exceptions

    # ------------------------------------------------------------------
    # Transaction control
    # ------------------------------------------------------------------

    async def commit(self) -> None:
        """Commit the current transaction."""
        if self.session is None:
            raise RuntimeError("UnitOfWork is not active")
        await self.session.commit()
        logger.debug("UnitOfWork committed (schema=%s)", self._schema)

    async def rollback(self) -> None:
        """Roll back the current transaction."""
        if self.session is None:
            raise RuntimeError("UnitOfWork is not active")
        await self.session.rollback()
        logger.debug("UnitOfWork rolled back (schema=%s)", self._schema)

    @asynccontextmanager
    async def savepoint(self) -> AsyncIterator[_Savepoint]:
        """Open a savepoint (nested transaction).

        Usage::

            async with uow.savepoint() as sp:
                await uow.agents.create(agent)
                await sp.commit()
        """
        if self.session is None:
            raise RuntimeError("UnitOfWork is not active")
        sp = _Savepoint(self.session)
        async with sp:
            yield sp

    # ------------------------------------------------------------------
    # Repository access (lazy)
    # ------------------------------------------------------------------

    def repository(self, model_class: type) -> Any:
        """Return a lazily-initialised ``BaseRepository`` for *model_class*.

        Repositories are cached for the lifetime of this UnitOfWork so that
        they share the same session.

        Args:
            model_class: A SQLAlchemy-mapped model class.

        Returns:
            A :class:`BaseRepository` instance bound to the current session.
        """
        from .base import BaseRepository

        key = model_class.__name__
        if key not in self._repositories:
            if self.session is None:
                raise RuntimeError("UnitOfWork is not active")
            self._repositories[key] = BaseRepository(self.session, model_class)
        return self._repositories[key]
