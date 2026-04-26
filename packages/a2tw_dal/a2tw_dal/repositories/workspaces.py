"""
Repositories for the ``workspaces`` schema.

Covers: Workspace, WorkspaceMOB, and the three 1:1 config tables
(Memory, Validation, Observability).
"""
from __future__ import annotations

from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..base import BaseRepository
from ..models.workspaces import (
    Workspace,
    WorkspaceMemoryConfig,
    WorkspaceMOB,
    WorkspaceObservabilityConfig,
    WorkspaceValidationConfig,
)


# ---------------------------------------------------------------------------
# Workspace
# ---------------------------------------------------------------------------

class WorkspaceRepository(BaseRepository[Workspace]):
    """Queries against the ``workspaces.workspaces`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, Workspace)

    async def get_by_user(self, user_id: UUID) -> list[Workspace]:
        stmt = (
            select(Workspace)
            .where(Workspace.user_id == user_id)
            .order_by(Workspace.updated_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_with_mobs(self, workspace_id: UUID) -> Workspace | None:
        """Eagerly load the workspace together with its MOB associations."""
        stmt = (
            select(Workspace)
            .options(selectinload(Workspace.workspace_mobs))
            .where(Workspace.id == workspace_id)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def count_by_user(self, user_id: UUID) -> int:
        stmt = (
            select(func.count())
            .select_from(Workspace)
            .where(Workspace.user_id == user_id)
        )
        return (await self._session.execute(stmt)).scalar_one()


# ---------------------------------------------------------------------------
# WorkspaceMOB
# ---------------------------------------------------------------------------

class WorkspaceMOBRepository(BaseRepository[WorkspaceMOB]):
    """Queries against the ``workspaces.workspace_mobs`` join table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, WorkspaceMOB)

    async def get_mobs(self, workspace_id: UUID) -> list[WorkspaceMOB]:
        stmt = (
            select(WorkspaceMOB)
            .where(WorkspaceMOB.workspace_id == workspace_id)
            .order_by(WorkspaceMOB.added_at)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def set_mobs(
        self,
        workspace_id: UUID,
        mob_ids: list[UUID],
    ) -> list[WorkspaceMOB]:
        """Replace the full set of MOBs assigned to a workspace."""
        await self._session.execute(
            delete(WorkspaceMOB).where(WorkspaceMOB.workspace_id == workspace_id)
        )

        associations: list[WorkspaceMOB] = []
        for mob_id in mob_ids:
            assoc = WorkspaceMOB(workspace_id=workspace_id, mob_id=mob_id)
            self._session.add(assoc)
            associations.append(assoc)

        await self._session.flush()
        return associations

    async def remove_mob(self, workspace_id: UUID, mob_id: UUID) -> None:
        await self._session.execute(
            delete(WorkspaceMOB).where(
                WorkspaceMOB.workspace_id == workspace_id,
                WorkspaceMOB.mob_id == mob_id,
            )
        )


# ---------------------------------------------------------------------------
# WorkspaceConfig — unified facade over the four 1:1 config tables
# ---------------------------------------------------------------------------

class WorkspaceConfigRepository:
    """Convenience facade for workspace-level configuration tables.

    Not a BaseRepository subclass because it manages four distinct model types.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # -- helpers --

    async def _get_one(self, model: type, ws_id: UUID):  # noqa: ANN202
        stmt = select(model).where(model.workspace_id == ws_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def _upsert(self, model: type, ws_id: UUID, data: dict):  # noqa: ANN202
        existing = await self._get_one(model, ws_id)
        if existing is not None:
            for key, value in data.items():
                setattr(existing, key, value)
            await self._session.flush()
            return existing

        obj = model(workspace_id=ws_id, **data)
        self._session.add(obj)
        await self._session.flush()
        return obj

    # -- Memory config --

    async def get_memory_config(self, ws_id: UUID) -> WorkspaceMemoryConfig | None:
        return await self._get_one(WorkspaceMemoryConfig, ws_id)

    async def upsert_memory_config(
        self, ws_id: UUID, data: dict
    ) -> WorkspaceMemoryConfig:
        return await self._upsert(WorkspaceMemoryConfig, ws_id, data)

    # -- Validation config --

    async def get_validation_config(
        self, ws_id: UUID
    ) -> WorkspaceValidationConfig | None:
        return await self._get_one(WorkspaceValidationConfig, ws_id)

    async def upsert_validation_config(
        self, ws_id: UUID, data: dict
    ) -> WorkspaceValidationConfig:
        return await self._upsert(WorkspaceValidationConfig, ws_id, data)

    # -- Observability config --

    async def get_observability_config(
        self, ws_id: UUID
    ) -> WorkspaceObservabilityConfig | None:
        return await self._get_one(WorkspaceObservabilityConfig, ws_id)

    async def upsert_observability_config(
        self, ws_id: UUID, data: dict
    ) -> WorkspaceObservabilityConfig:
        return await self._upsert(WorkspaceObservabilityConfig, ws_id, data)

