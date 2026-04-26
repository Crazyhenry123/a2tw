"""Admin quota template management routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.dependencies import require_global_admin
from app.dependencies import get_session
from app.schemas.quota import QuotaTemplateCreate, QuotaTemplateResponse, QuotaTemplateUpdate

router = APIRouter(prefix="/admin/quotas", tags=["admin-quotas"])


@router.get("")
async def list_quota_templates(
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(
        text(
            "SELECT id, name, max_workspaces, max_mobs_per_workspace, max_agents,"
            " max_deployed_systems, monthly_token_limit, storage_limit_bytes,"
            " created_at, updated_at FROM identity.quota_templates ORDER BY name"
        )
    )
    return [_qt_row_to_dict(row) for row in result.mappings()]


@router.post("", status_code=201, response_model=QuotaTemplateResponse)
async def create_quota_template(
    body: QuotaTemplateCreate,
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    qt_id = str(uuid.uuid4())
    await session.execute(
        text(
            "INSERT INTO identity.quota_templates"
            " (id, name, max_workspaces, max_mobs_per_workspace, max_agents,"
            "  max_deployed_systems, monthly_token_limit, storage_limit_bytes)"
            " VALUES (:id, :name, :mw, :mmw, :ma, :mds, :mtl, :slb)"
        ),
        {
            "id": qt_id,
            "name": body.name,
            "mw": body.max_workspaces,
            "mmw": body.max_mobs_per_workspace,
            "ma": body.max_agents,
            "mds": body.max_deployed_systems,
            "mtl": body.monthly_token_limit,
            "slb": body.storage_limit_bytes,
        },
    )
    await session.commit()

    result = await session.execute(
        text(
            "SELECT id, name, max_workspaces, max_mobs_per_workspace, max_agents,"
            " max_deployed_systems, monthly_token_limit, storage_limit_bytes,"
            " created_at, updated_at FROM identity.quota_templates WHERE id = :id"
        ),
        {"id": qt_id},
    )
    return _qt_row_to_dict(result.mappings().first())


@router.get("/{template_id}", response_model=QuotaTemplateResponse)
async def get_quota_template(
    template_id: str,
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(
        text(
            "SELECT id, name, max_workspaces, max_mobs_per_workspace, max_agents,"
            " max_deployed_systems, monthly_token_limit, storage_limit_bytes,"
            " created_at, updated_at FROM identity.quota_templates WHERE id = :id"
        ),
        {"id": template_id},
    )
    row = result.mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Quota template not found")
    return _qt_row_to_dict(row)


@router.patch("/{template_id}", response_model=QuotaTemplateResponse)
async def update_quota_template(
    template_id: str,
    body: QuotaTemplateUpdate,
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    fields = body.model_dump(exclude_none=True)
    if not fields:
        raise HTTPException(status_code=400, detail="No fields to update")

    set_clause = ", ".join(f"{k} = :{k}" for k in fields)
    await session.execute(
        text(
            f"UPDATE identity.quota_templates SET {set_clause}, updated_at = NOW()"
            " WHERE id = :tid"
        ),
        {**fields, "tid": template_id},
    )
    await session.commit()

    result = await session.execute(
        text(
            "SELECT id, name, max_workspaces, max_mobs_per_workspace, max_agents,"
            " max_deployed_systems, monthly_token_limit, storage_limit_bytes,"
            " created_at, updated_at FROM identity.quota_templates WHERE id = :id"
        ),
        {"id": template_id},
    )
    row = result.mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Quota template not found")
    return _qt_row_to_dict(row)


def _qt_row_to_dict(row) -> dict:
    return {
        "id": str(row["id"]),
        "name": row["name"],
        "max_workspaces": row["max_workspaces"],
        "max_mobs_per_workspace": row["max_mobs_per_workspace"],
        "max_agents": row["max_agents"],
        "max_deployed_systems": row["max_deployed_systems"],
        "monthly_token_limit": row["monthly_token_limit"],
        "storage_limit_bytes": row["storage_limit_bytes"],
        "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else "",
    }
