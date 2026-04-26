"""
Repositories for the ``skills`` schema.

Covers: Skill, SkillVersion, SkillApproval.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..base import BaseRepository
from ..models.skills import Skill, SkillApproval, SkillVersion


# ---------------------------------------------------------------------------
# Skill
# ---------------------------------------------------------------------------

class SkillRepository(BaseRepository[Skill]):
    """Queries against the ``skills.skills`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Skill)

    async def search(
        self,
        *,
        category: str | None = None,
        role_type: str | None = None,
        source: str | None = None,
        status: str | None = None,
        query_str: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> list[Skill]:
        """Marketplace search with optional filters and full-text matching."""
        stmt = select(Skill)

        if category is not None:
            stmt = stmt.where(Skill.category == category)
        if source is not None:
            stmt = stmt.where(Skill.source == source)
        if status is not None:
            stmt = stmt.where(Skill.status == status)
        if role_type is not None:
            stmt = stmt.where(Skill.compatible_role_types.contains([role_type]))
        if query_str is not None:
            pattern = f"%{query_str}%"
            stmt = stmt.where(
                Skill.name.ilike(pattern) | Skill.description.ilike(pattern)
            )

        stmt = stmt.order_by(Skill.updated_at.desc()).offset(offset).limit(limit)
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_by_user(self, user_id: UUID) -> list[Skill]:
        stmt = (
            select(Skill)
            .where(Skill.owner_id == user_id)
            .order_by(Skill.updated_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_approved_for_user(self, user_id: UUID) -> list[Skill]:
        """Return skills owned by a user that are approved or published."""
        stmt = (
            select(Skill)
            .where(
                Skill.owner_id == user_id,
                Skill.status.in_(["approved", "published"]),
            )
            .order_by(Skill.name)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def update_status(self, skill_id: UUID, new_status: str) -> None:
        stmt = (
            update(Skill)
            .where(Skill.id == skill_id)
            .values(status=new_status)
        )
        await self._session.execute(stmt)


# ---------------------------------------------------------------------------
# SkillVersion
# ---------------------------------------------------------------------------

class SkillVersionRepository(BaseRepository[SkillVersion]):
    """Queries against the ``skills.skill_versions`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, SkillVersion)

    async def get_versions(self, skill_id: UUID) -> list[SkillVersion]:
        stmt = (
            select(SkillVersion)
            .where(SkillVersion.skill_id == skill_id)
            .order_by(SkillVersion.version_number.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_latest_version(self, skill_id: UUID) -> SkillVersion | None:
        stmt = (
            select(SkillVersion)
            .where(SkillVersion.skill_id == skill_id)
            .order_by(SkillVersion.version_number.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def create_version(
        self,
        skill_id: UUID,
        data: dict,
    ) -> SkillVersion:
        """Create a new immutable version, auto-incrementing ``version_number``."""
        latest = await self.get_latest_version(skill_id)
        next_num = (latest.version_number + 1) if latest else 1

        version = SkillVersion(
            skill_id=skill_id,
            version_number=next_num,
            **data,
        )
        self._session.add(version)
        await self._session.flush()
        return version


# ---------------------------------------------------------------------------
# SkillApproval
# ---------------------------------------------------------------------------

class SkillApprovalRepository(BaseRepository[SkillApproval]):
    """Queries against the ``skills.skill_approvals`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, SkillApproval)

    async def get_pending(self) -> list[SkillApproval]:
        stmt = (
            select(SkillApproval)
            .where(SkillApproval.status == "pending")
            .order_by(SkillApproval.submitted_at.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_for_skill(self, skill_id: UUID) -> list[SkillApproval]:
        stmt = (
            select(SkillApproval)
            .where(SkillApproval.skill_id == skill_id)
            .order_by(SkillApproval.submitted_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def create_approval(self, data: dict) -> SkillApproval:
        approval = SkillApproval(**data)
        self._session.add(approval)
        await self._session.flush()
        return approval

    async def update_decision(
        self,
        approval_id: UUID,
        status: str,
        comment: str | None,
        reviewer_id: UUID,
    ) -> None:
        """Record an admin's approval / rejection / changes-requested decision."""
        stmt = (
            update(SkillApproval)
            .where(SkillApproval.id == approval_id)
            .values(
                status=status,
                review_comment=comment,
                reviewer_id=reviewer_id,
                reviewed_at=datetime.now(timezone.utc),
            )
        )
        await self._session.execute(stmt)
