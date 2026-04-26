"""
Repositories for the ``knowledge`` schema.

Covers: KnowledgeBase.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..base import BaseRepository
from ..models.knowledge import KnowledgeBase


# ---------------------------------------------------------------------------
# KnowledgeBase
# ---------------------------------------------------------------------------

class KnowledgeBaseRepository(BaseRepository[KnowledgeBase]):
    """Queries against the ``knowledge.knowledge_bases`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, KnowledgeBase)

    async def get_by_owner(
        self,
        owner_id: UUID,
        owner_type: str | None = None,
    ) -> list[KnowledgeBase]:
        """Return all knowledge bases owned by a given user or organization."""
        stmt = select(KnowledgeBase).where(KnowledgeBase.owner_id == owner_id)
        if owner_type is not None:
            stmt = stmt.where(KnowledgeBase.owner_type == owner_type)
        stmt = stmt.order_by(KnowledgeBase.updated_at.desc())
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_published(self) -> list[KnowledgeBase]:
        """Return all published knowledge bases."""
        stmt = (
            select(KnowledgeBase)
            .where(KnowledgeBase.status == "published")
            .order_by(KnowledgeBase.name)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_by_category(self, category: str) -> list[KnowledgeBase]:
        """Return knowledge bases in a given category."""
        stmt = (
            select(KnowledgeBase)
            .where(KnowledgeBase.category == category)
            .order_by(KnowledgeBase.name)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def search(
        self,
        *,
        query_str: str | None = None,
        owner_id: UUID | None = None,
        status: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> list[KnowledgeBase]:
        """Search knowledge bases with optional filters and text matching."""
        stmt = select(KnowledgeBase)

        if owner_id is not None:
            stmt = stmt.where(KnowledgeBase.owner_id == owner_id)
        if status is not None:
            stmt = stmt.where(KnowledgeBase.status == status)
        if query_str is not None:
            pattern = f"%{query_str}%"
            stmt = stmt.where(
                KnowledgeBase.name.ilike(pattern)
                | KnowledgeBase.description.ilike(pattern)
            )

        stmt = stmt.order_by(KnowledgeBase.updated_at.desc()).offset(offset).limit(limit)
        return list((await self._session.execute(stmt)).scalars().all())

    async def update_status(self, kb_id: UUID, status: str) -> None:
        """Update the status of a knowledge base."""
        stmt = (
            update(KnowledgeBase)
            .where(KnowledgeBase.id == kb_id)
            .values(status=status)
        )
        await self._session.execute(stmt)

    async def update_index_status(
        self,
        kb_id: UUID,
        document_count: int,
        last_indexed_at: datetime | None = None,
    ) -> None:
        """Update indexing metadata after a successful ingestion job."""
        if last_indexed_at is None:
            last_indexed_at = datetime.now(timezone.utc)
        stmt = (
            update(KnowledgeBase)
            .where(KnowledgeBase.id == kb_id)
            .values(
                document_count=document_count,
                last_indexed_at=last_indexed_at,
            )
        )
        await self._session.execute(stmt)
