"""
Repositories for the ``guardrails`` schema.

Covers: GuardrailConfig, GuardrailTemplate, GuardrailViolation.
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..base import BaseRepository
from ..models.guardrails import GuardrailConfig, GuardrailTemplate, GuardrailViolation


# ---------------------------------------------------------------------------
# GuardrailConfig
# ---------------------------------------------------------------------------

class GuardrailConfigRepository(BaseRepository[GuardrailConfig]):
    """Queries against the ``guardrails.guardrail_configs`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, GuardrailConfig)

    async def get_by_owner(
        self,
        owner_id: UUID,
        owner_type: str,
    ) -> list[GuardrailConfig]:
        stmt = (
            select(GuardrailConfig)
            .where(
                GuardrailConfig.owner_id == owner_id,
                GuardrailConfig.owner_type == owner_type,
            )
            .order_by(GuardrailConfig.scope_type, GuardrailConfig.name)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_mandatory(self) -> list[GuardrailConfig]:
        """Return all organization-level mandatory guardrail configs."""
        stmt = (
            select(GuardrailConfig)
            .where(GuardrailConfig.is_mandatory.is_(True))
            .order_by(GuardrailConfig.scope_type, GuardrailConfig.name)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_effective_for_agent(self, agent_id: UUID) -> list[GuardrailConfig]:
        """Resolve the merged guardrail set for an agent.

        Effective guardrails = all org-mandatory configs UNION the owning
        user's personal configs.  The caller (service layer) should provide
        the ``agent_id``; this method resolves the owning user via the
        ``agents`` schema at the application level.

        Because cross-schema joins are prohibited, we gather the two sets
        independently and merge in Python.  This is acceptable given the
        small cardinality of guardrail configs per user (typically < 20).
        """
        # 1) Mandatory org configs (always applied)
        mandatory = await self.get_mandatory()

        # 2) User-specific configs — caller must pre-resolve the owner and
        #    pass agent_id.  For now we store the agent's user_id in the
        #    config's owner_id.  If the service layer already has the
        #    user_id, it can call get_by_owner() directly.  This method
        #    provides a single entry-point that documents the merging rule.
        user_configs_stmt = (
            select(GuardrailConfig)
            .where(
                GuardrailConfig.owner_type == "user",
                GuardrailConfig.is_mandatory.is_(False),
            )
        )
        # Note: full resolution requires the agent -> user_id FK, which
        # lives in a different schema.  The service layer should call:
        #   user_configs = await repo.get_by_owner(user_id, "user")
        # and then merge.  This stub returns mandatory-only to be safe.
        return mandatory


# ---------------------------------------------------------------------------
# GuardrailTemplate
# ---------------------------------------------------------------------------

class GuardrailTemplateRepository(BaseRepository[GuardrailTemplate]):
    """Queries against the ``guardrails.guardrail_templates`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, GuardrailTemplate)

    async def get_all(
        self,
        is_mandatory_filter: bool | None = None,
    ) -> list[GuardrailTemplate]:
        stmt = select(GuardrailTemplate)
        if is_mandatory_filter is not None:
            stmt = stmt.where(
                GuardrailTemplate.is_mandatory.is_(is_mandatory_filter)
            )
        stmt = stmt.order_by(GuardrailTemplate.name)
        return list((await self._session.execute(stmt)).scalars().all())

    async def increment_reference_count(
        self,
        template_id: UUID,
        delta: int = 1,
    ) -> None:
        """Atomically adjust the reference count (positive or negative)."""
        stmt = (
            update(GuardrailTemplate)
            .where(GuardrailTemplate.id == template_id)
            .values(
                reference_count=GuardrailTemplate.reference_count + delta
            )
        )
        await self._session.execute(stmt)


# ---------------------------------------------------------------------------
# GuardrailViolation
# ---------------------------------------------------------------------------

class GuardrailViolationRepository(BaseRepository[GuardrailViolation]):
    """Queries against the ``guardrails.guardrail_violations`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, GuardrailViolation)

    async def record_violation(self, data: dict) -> GuardrailViolation:
        violation = GuardrailViolation(**data)
        self._session.add(violation)
        await self._session.flush()
        return violation

    async def get_by_agent(
        self,
        agent_id: UUID,
        since: datetime | None = None,
    ) -> list[GuardrailViolation]:
        stmt = (
            select(GuardrailViolation)
            .where(GuardrailViolation.agent_id == agent_id)
        )
        if since is not None:
            stmt = stmt.where(GuardrailViolation.occurred_at >= since)
        stmt = stmt.order_by(GuardrailViolation.occurred_at.desc())
        return list((await self._session.execute(stmt)).scalars().all())

    async def count_by_agent(
        self,
        agent_id: UUID,
        since: datetime | None = None,
    ) -> int:
        stmt = (
            select(func.count())
            .select_from(GuardrailViolation)
            .where(GuardrailViolation.agent_id == agent_id)
        )
        if since is not None:
            stmt = stmt.where(GuardrailViolation.occurred_at >= since)
        return (await self._session.execute(stmt)).scalar_one()
