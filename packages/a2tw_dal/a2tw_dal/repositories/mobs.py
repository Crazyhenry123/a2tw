"""
Repositories for the ``mobs`` schema.

Covers: MOB, MOBMember, MOBMemoryConfig / MOBSandboxConfig / MOBHarness.
"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..base import BaseRepository
from ..models.mobs import (
    MOB,
    MOBHarness,
    MOBKnowledgeBase,
    MOBMember,
    MOBMemoryConfig,
    MOBSandboxConfig,
)


# ---------------------------------------------------------------------------
# MOB
# ---------------------------------------------------------------------------

class MOBRepository(BaseRepository[MOB]):
    """Queries against the ``mobs.mobs`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, MOB)

    async def get_by_user(self, user_id: UUID) -> list[MOB]:
        stmt = (
            select(MOB)
            .where(MOB.user_id == user_id)
            .order_by(MOB.updated_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_with_members(self, mob_id: UUID) -> MOB | None:
        """Eagerly load the MOB together with its member associations."""
        stmt = (
            select(MOB)
            .options(selectinload(MOB.members))
            .where(MOB.id == mob_id)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_workspace(
        self,
        workspace_id: UUID,
        mob_ids: list[UUID],
    ) -> list[MOB]:
        """Fetch MOBs that belong to *mob_ids* (derived from WorkspaceMOB).

        The ``workspace_id`` parameter is accepted for clarity and logging but
        the actual filtering uses the pre-resolved ``mob_ids`` list because
        the workspace-MOB relationship lives in the ``workspaces`` schema.
        """
        if not mob_ids:
            return []
        stmt = (
            select(MOB)
            .where(MOB.id.in_(mob_ids))
            .order_by(MOB.name)
        )
        return list((await self._session.execute(stmt)).scalars().all())


# ---------------------------------------------------------------------------
# MOBMember
# ---------------------------------------------------------------------------

class MOBMemberRepository(BaseRepository[MOBMember]):
    """Queries against the ``mobs.mob_members`` join table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, MOBMember)

    async def get_members(self, mob_id: UUID) -> list[MOBMember]:
        stmt = (
            select(MOBMember)
            .where(MOBMember.mob_id == mob_id)
            .order_by(MOBMember.execution_order)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def set_members(
        self,
        mob_id: UUID,
        agent_ids: list[UUID],
        roles: dict[UUID, str] | None = None,
    ) -> list[MOBMember]:
        """Replace all members of a MOB atomically.

        ``roles`` is an optional mapping of agent_id -> role_in_mob.
        """
        # Delete existing
        await self._session.execute(
            delete(MOBMember).where(MOBMember.mob_id == mob_id)
        )

        # Insert new
        roles = roles or {}
        members: list[MOBMember] = []
        for idx, agent_id in enumerate(agent_ids):
            m = MOBMember(
                mob_id=mob_id,
                agent_id=agent_id,
                role_in_mob=roles.get(agent_id),
                execution_order=idx,
            )
            self._session.add(m)
            members.append(m)

        await self._session.flush()
        return members

    async def remove_agent_from_all_mobs(self, agent_id: UUID) -> int:
        """Remove an agent from every MOB it belongs to.

        Returns the number of membership rows deleted.
        """
        result = await self._session.execute(
            delete(MOBMember).where(MOBMember.agent_id == agent_id)
        )
        return result.rowcount  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# MOBConfig — unified access to the three 1:1 config tables
# ---------------------------------------------------------------------------

class MOBConfigRepository:
    """Convenience facade over MOBMemoryConfig, MOBSandboxConfig, and MOBHarness.

    Not a BaseRepository subclass because it manages three distinct model
    types behind a single interface.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # -- Memory config --

    async def get_memory_config(self, mob_id: UUID) -> MOBMemoryConfig | None:
        stmt = select(MOBMemoryConfig).where(MOBMemoryConfig.mob_id == mob_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def upsert_memory_config(
        self,
        mob_id: UUID,
        data: dict,
    ) -> MOBMemoryConfig:
        existing = await self.get_memory_config(mob_id)
        if existing is not None:
            for key, value in data.items():
                setattr(existing, key, value)
            await self._session.flush()
            return existing

        config = MOBMemoryConfig(mob_id=mob_id, **data)
        self._session.add(config)
        await self._session.flush()
        return config

    # -- Sandbox config --

    async def get_sandbox_config(self, mob_id: UUID) -> MOBSandboxConfig | None:
        stmt = select(MOBSandboxConfig).where(MOBSandboxConfig.mob_id == mob_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def upsert_sandbox_config(
        self,
        mob_id: UUID,
        data: dict,
    ) -> MOBSandboxConfig:
        existing = await self.get_sandbox_config(mob_id)
        if existing is not None:
            for key, value in data.items():
                setattr(existing, key, value)
            await self._session.flush()
            return existing

        config = MOBSandboxConfig(mob_id=mob_id, **data)
        self._session.add(config)
        await self._session.flush()
        return config

    # -- Harness --

    async def get_harness(self, mob_id: UUID) -> MOBHarness | None:
        stmt = select(MOBHarness).where(MOBHarness.mob_id == mob_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def upsert_harness(
        self,
        mob_id: UUID,
        data: dict,
    ) -> MOBHarness:
        existing = await self.get_harness(mob_id)
        if existing is not None:
            for key, value in data.items():
                setattr(existing, key, value)
            await self._session.flush()
            return existing

        harness = MOBHarness(mob_id=mob_id, **data)
        self._session.add(harness)
        await self._session.flush()
        return harness

    # -- Knowledge Bases --

    async def get_knowledge_bases(self, mob_id: UUID) -> list[MOBKnowledgeBase]:
        """Return all knowledge base links for a MOB."""
        stmt = (
            select(MOBKnowledgeBase)
            .where(MOBKnowledgeBase.mob_id == mob_id)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def set_knowledge_bases(
        self,
        mob_id: UUID,
        bindings: list[dict],
    ) -> list[MOBKnowledgeBase]:
        """Replace all knowledge base links for a MOB atomically.

        Each entry in *bindings* must contain at least ``knowledge_base_id``
        and may include ``access_scope`` and ``allowed_agent_ids``.
        """
        # Delete existing
        await self._session.execute(
            delete(MOBKnowledgeBase).where(MOBKnowledgeBase.mob_id == mob_id)
        )

        # Insert new
        kb_links: list[MOBKnowledgeBase] = []
        for binding in bindings:
            kb = MOBKnowledgeBase(
                mob_id=mob_id,
                knowledge_base_id=binding["knowledge_base_id"],
                access_scope=binding.get("access_scope", "all_members"),
                allowed_agent_ids=binding.get("allowed_agent_ids"),
            )
            self._session.add(kb)
            kb_links.append(kb)

        await self._session.flush()
        return kb_links

    async def remove_knowledge_base(self, mob_id: UUID, kb_id: UUID) -> None:
        """Remove a single knowledge base link from a MOB."""
        await self._session.execute(
            delete(MOBKnowledgeBase).where(
                MOBKnowledgeBase.mob_id == mob_id,
                MOBKnowledgeBase.knowledge_base_id == kb_id,
            )
        )
        await self._session.flush()
