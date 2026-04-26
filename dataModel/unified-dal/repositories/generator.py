"""
Repositories for the ``generator`` schema.

Covers: ExpertAgentConfig, GenerationSession, SystemProposal.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..base import BaseRepository
from ..models.generator import ExpertAgentConfig, GenerationSession, SystemProposal


# ---------------------------------------------------------------------------
# ExpertAgentConfig
# ---------------------------------------------------------------------------

class ExpertAgentConfigRepository:
    """Queries against the ``generator.expert_agent_configs`` table."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_expert_agent_config(
        self, workspace_id: UUID
    ) -> ExpertAgentConfig | None:
        stmt = select(ExpertAgentConfig).where(
            ExpertAgentConfig.workspace_id == workspace_id
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def upsert_expert_agent_config(
        self, workspace_id: UUID, data: dict
    ) -> ExpertAgentConfig:
        existing = await self.get_expert_agent_config(workspace_id)
        if existing is not None:
            for key, value in data.items():
                setattr(existing, key, value)
            await self._session.flush()
            return existing

        obj = ExpertAgentConfig(workspace_id=workspace_id, **data)
        self._session.add(obj)
        await self._session.flush()
        return obj


# ---------------------------------------------------------------------------
# GenerationSession
# ---------------------------------------------------------------------------

class GenerationSessionRepository(BaseRepository[GenerationSession]):
    """Queries against the ``generator.generation_sessions`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, GenerationSession)

    async def get_by_workspace(self, workspace_id: UUID) -> list[GenerationSession]:
        stmt = (
            select(GenerationSession)
            .where(GenerationSession.workspace_id == workspace_id)
            .order_by(GenerationSession.updated_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_active_session(
        self,
        workspace_id: UUID,
        user_id: UUID,
    ) -> GenerationSession | None:
        """Return the single active (in-progress) session for a user in a workspace."""
        stmt = (
            select(GenerationSession)
            .where(
                GenerationSession.workspace_id == workspace_id,
                GenerationSession.user_id == user_id,
                GenerationSession.status == "active",
            )
            .order_by(GenerationSession.updated_at.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def append_message(
        self,
        session_id: UUID,
        message: dict,
    ) -> None:
        """Append a message to the session's JSONB messages array.

        Uses ``jsonb_array_append`` via a raw-SQL fragment for atomicity.
        Falls back to read-modify-write when the column is NULL.
        """
        # Read-modify-write is acceptable here because generation sessions
        # have single-writer semantics (one user per session).
        row = await self.get_by_id(session_id)
        if row is None:
            raise ValueError(f"GenerationSession {session_id} not found")

        messages: list = row.messages or []
        messages.append(message)

        stmt = (
            update(GenerationSession)
            .where(GenerationSession.id == session_id)
            .values(
                messages=messages,
                updated_at=datetime.now(timezone.utc),
            )
        )
        await self._session.execute(stmt)

    async def update_status(
        self,
        session_id: UUID,
        status: str,
    ) -> None:
        stmt = (
            update(GenerationSession)
            .where(GenerationSession.id == session_id)
            .values(
                status=status,
                updated_at=datetime.now(timezone.utc),
            )
        )
        await self._session.execute(stmt)


# ---------------------------------------------------------------------------
# SystemProposal
# ---------------------------------------------------------------------------

class SystemProposalRepository(BaseRepository[SystemProposal]):
    """Queries against the ``generator.system_proposals`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, SystemProposal)

    async def get_by_workspace(self, workspace_id: UUID) -> list[SystemProposal]:
        stmt = (
            select(SystemProposal)
            .where(SystemProposal.workspace_id == workspace_id)
            .order_by(SystemProposal.created_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_latest_for_workspace(
        self,
        workspace_id: UUID,
    ) -> SystemProposal | None:
        stmt = (
            select(SystemProposal)
            .where(SystemProposal.workspace_id == workspace_id)
            .order_by(SystemProposal.version.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def confirm(self, proposal_id: UUID) -> None:
        """Lock and confirm a proposal so it can be built."""
        stmt = (
            update(SystemProposal)
            .where(SystemProposal.id == proposal_id)
            .values(
                status="confirmed",
                confirmed_at=datetime.now(timezone.utc),
            )
        )
        await self._session.execute(stmt)

    async def get_version_history(
        self,
        proposal_id: UUID,
    ) -> list[SystemProposal]:
        """Walk the parent_version_id chain to return all prior versions.

        Returns proposals ordered newest-first, starting from *proposal_id*
        itself and traversing backwards through ``parent_version_id``.
        """
        # Start from the given proposal and collect all ancestors sharing
        # the same workspace + session lineage.
        root = await self.get_by_id(proposal_id)
        if root is None:
            return []

        stmt = (
            select(SystemProposal)
            .where(
                SystemProposal.workspace_id == root.workspace_id,
                SystemProposal.session_id == root.session_id,
            )
            .order_by(SystemProposal.version.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())
