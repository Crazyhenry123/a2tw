"""
Repositories for the ``agents`` schema.

Covers: Agent, AgentHarness, AgentTemplate.
"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..base import BaseRepository
from ..models.agents import Agent, AgentHarness, AgentSkillBinding, AgentTemplate


# ---------------------------------------------------------------------------
# Agent
# ---------------------------------------------------------------------------

class AgentRepository(BaseRepository[Agent]):
    """Queries against the ``agents.agents`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Agent)

    async def get_by_user(
        self,
        user_id: UUID,
        status_filter: str | None = None,
    ) -> list[Agent]:
        stmt = select(Agent).where(Agent.user_id == user_id)
        if status_filter is not None:
            stmt = stmt.where(Agent.status == status_filter)
        stmt = stmt.order_by(Agent.updated_at.desc())
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_with_skills(self, agent_id: UUID) -> Agent | None:
        """Eagerly load the agent together with its skill bindings."""
        stmt = (
            select(Agent)
            .options(selectinload(Agent.skill_bindings))
            .where(Agent.id == agent_id)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_ids(self, agent_ids: list[UUID]) -> list[Agent]:
        """Batch-fetch agents by a list of IDs (avoids N+1)."""
        if not agent_ids:
            return []
        stmt = select(Agent).where(Agent.id.in_(agent_ids))
        return list((await self._session.execute(stmt)).scalars().all())

    async def count_by_user(self, user_id: UUID) -> int:
        stmt = select(func.count()).select_from(Agent).where(Agent.user_id == user_id)
        return (await self._session.execute(stmt)).scalar_one()

    async def duplicate_agent(self, agent_id: UUID) -> Agent:
        """Duplicate an agent including its harness and skill bindings.

        Creates a new agent with the same configuration but a new UUID and
        the name suffixed with ``" (Copy)"``.  The harness row and all skill
        bindings are copied to the new agent.

        Returns:
            The newly created :class:`Agent`.

        Raises:
            ValueError: If the source agent does not exist.
        """
        # 1. Fetch source agent with skills eagerly loaded
        stmt = (
            select(Agent)
            .options(selectinload(Agent.skill_bindings))
            .where(Agent.id == agent_id)
        )
        source = (await self._session.execute(stmt)).scalar_one_or_none()
        if source is None:
            raise ValueError(f"Agent {agent_id} not found")

        # 2. Create new agent with same config
        new_agent = Agent(
            user_id=source.user_id,
            name=f"{source.name} (Copy)",
            description=source.description,
            role_type=source.role_type,
            model_id=source.model_id,
            system_prompt=source.system_prompt,
            workload_identity_id=source.workload_identity_id,
            status=source.status,
        )
        self._session.add(new_agent)
        await self._session.flush()

        # 3. Copy harness if present
        harness_stmt = select(AgentHarness).where(AgentHarness.agent_id == agent_id)
        source_harness = (await self._session.execute(harness_stmt)).scalar_one_or_none()
        if source_harness is not None:
            new_harness = AgentHarness(
                agent_id=new_agent.id,
                input_spec=source_harness.input_spec,
                output_spec=source_harness.output_spec,
                tool_failure=source_harness.tool_failure,
                timeout=source_harness.timeout,
                boundaries=source_harness.boundaries,
            )
            self._session.add(new_harness)

        # 4. Copy skill bindings
        for binding in source.skill_bindings:
            new_binding = AgentSkillBinding(
                agent_id=new_agent.id,
                skill_id=binding.skill_id,
            )
            self._session.add(new_binding)

        await self._session.flush()
        await self._session.refresh(new_agent)
        return new_agent


# ---------------------------------------------------------------------------
# AgentHarness
# ---------------------------------------------------------------------------

class AgentHarnessRepository(BaseRepository[AgentHarness]):
    """Queries against the ``agents.agent_harness`` table (1:1 with Agent)."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, AgentHarness)

    async def get_for_agent(self, agent_id: UUID) -> AgentHarness | None:
        stmt = select(AgentHarness).where(AgentHarness.agent_id == agent_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def upsert(self, agent_id: UUID, harness_data: dict) -> AgentHarness:
        """Insert or update the harness config for an agent.

        Returns the persisted harness row after flush.
        """
        existing = await self.get_for_agent(agent_id)
        if existing is not None:
            for key, value in harness_data.items():
                setattr(existing, key, value)
            await self._session.flush()
            return existing

        harness = AgentHarness(agent_id=agent_id, **harness_data)
        self._session.add(harness)
        await self._session.flush()
        return harness


# ---------------------------------------------------------------------------
# AgentTemplate
# ---------------------------------------------------------------------------

class AgentTemplateRepository(BaseRepository[AgentTemplate]):
    """Queries against the ``agents.agent_templates`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, AgentTemplate)

    async def get_all_templates(self) -> list[AgentTemplate]:
        stmt = select(AgentTemplate).order_by(AgentTemplate.name)
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_by_role_type(self, role_type: str) -> list[AgentTemplate]:
        stmt = (
            select(AgentTemplate)
            .where(AgentTemplate.role_type == role_type)
            .order_by(AgentTemplate.name)
        )
        return list((await self._session.execute(stmt)).scalars().all())
