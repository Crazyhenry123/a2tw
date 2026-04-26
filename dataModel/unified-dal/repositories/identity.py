"""
Repositories for the ``identity`` schema.

Covers: User, Role, QuotaTemplate / QuotaUsage.
"""
from __future__ import annotations

from datetime import date
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..base import BaseRepository
from ..models.identity import QuotaTemplate, QuotaUsage, Role, User


# ---------------------------------------------------------------------------
# User
# ---------------------------------------------------------------------------

class UserRepository(BaseRepository[User]):
    """Queries against the ``identity.users`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, User)

    async def get_by_cognito_sub(self, sub: str) -> User | None:
        stmt = select(User).where(User.cognito_sub == sub)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        stmt = select(User).where(User.email == email)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_department(self, dept: str) -> list[User]:
        stmt = select(User).where(User.department == dept).order_by(User.display_name)
        return list((await self._session.execute(stmt)).scalars().all())

    async def search(
        self,
        query_str: str,
        offset: int = 0,
        limit: int = 50,
    ) -> list[User]:
        """Case-insensitive search across display_name, email, and department."""
        pattern = f"%{query_str}%"
        stmt = (
            select(User)
            .where(
                User.display_name.ilike(pattern)
                | User.email.ilike(pattern)
                | User.department.ilike(pattern)
            )
            .order_by(User.display_name)
            .offset(offset)
            .limit(limit)
        )
        return list((await self._session.execute(stmt)).scalars().all())


# ---------------------------------------------------------------------------
# Role
# ---------------------------------------------------------------------------

class RoleRepository(BaseRepository[Role]):
    """Queries against the ``identity.roles`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Role)

    async def get_by_name(self, name: str) -> Role | None:
        stmt = select(Role).where(Role.name == name)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_level(self, level: int) -> list[Role]:
        stmt = select(Role).where(Role.level == level).order_by(Role.name)
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_with_user_counts(self) -> list[tuple[Role, int]]:
        """Return every role alongside the number of users assigned to it."""
        stmt = (
            select(Role, func.count(User.id).label("user_count"))
            .outerjoin(User, User.role_id == Role.id)
            .group_by(Role.id)
            .order_by(Role.level, Role.name)
        )
        rows = (await self._session.execute(stmt)).all()
        return [(row[0], row[1]) for row in rows]


# ---------------------------------------------------------------------------
# Quota
# ---------------------------------------------------------------------------

class QuotaRepository(BaseRepository[QuotaTemplate]):
    """
    Queries against ``identity.quota_templates`` and
    ``identity.quota_usage``.
    """

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, QuotaTemplate)

    async def get_for_user(self, user_id: UUID) -> QuotaTemplate | None:
        """Resolve the quota template assigned to a user through their role."""
        stmt = (
            select(QuotaTemplate)
            .join(Role, Role.quota_template_id == QuotaTemplate.id)
            .join(User, User.role_id == Role.id)
            .where(User.id == user_id)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def check_quota(
        self,
        user_id: UUID,
        resource_type: str,
    ) -> tuple[int, int]:
        """Return ``(current_usage, limit)`` for a given resource type.

        The limit is derived from the user's role quota template.
        ``current_usage`` comes from the ``quota_usage`` tracking table.
        """
        # Current usage
        usage_stmt = (
            select(QuotaUsage.current_usage)
            .where(
                QuotaUsage.user_id == user_id,
                QuotaUsage.resource_type == resource_type,
            )
        )
        usage_row = (await self._session.execute(usage_stmt)).scalar_one_or_none()
        current: int = int(usage_row) if usage_row is not None else 0

        # Limit from quota template via user -> role -> template
        template = await self.get_for_user(user_id)
        if template is None:
            return (current, 0)

        limit_map: dict[str, int] = {
            "workspaces": template.max_workspaces,
            "mobs_per_workspace": template.max_mobs_per_workspace,
            "agents": template.max_agents,
            "deployed_systems": template.max_deployed_systems,
            "monthly_tokens": template.monthly_token_limit,
            "storage_bytes": template.storage_limit_bytes,
        }
        limit_value = limit_map.get(resource_type, 0)
        return (current, int(limit_value))

    async def increment_usage(
        self,
        user_id: UUID,
        resource_type: str,
        amount: int = 1,
    ) -> int:
        """Atomically increment usage counter and return the new value.

        If no usage row exists yet a new one is inserted.
        """
        # Try atomic increment first
        stmt = (
            update(QuotaUsage)
            .where(
                QuotaUsage.user_id == user_id,
                QuotaUsage.resource_type == resource_type,
            )
            .values(current_usage=QuotaUsage.current_usage + amount)
            .returning(QuotaUsage.current_usage)
        )
        result = (await self._session.execute(stmt)).scalar_one_or_none()
        if result is not None:
            return int(result)

        # Row does not exist — insert
        new_usage = QuotaUsage(
            user_id=user_id,
            resource_type=resource_type,
            current_usage=amount,
            period_start=date.today().replace(day=1),
        )
        self._session.add(new_usage)
        await self._session.flush()
        return amount
