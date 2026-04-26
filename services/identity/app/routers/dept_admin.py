"""Department admin: scoped user, resource, and knowledge-base management."""

from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.dependencies import check_dept_scope, require_dept_admin
from app.dependencies import get_session

router = APIRouter(prefix="/dept", tags=["dept-admin"])


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_department(user: dict, department_override: str | None) -> str:
    """Return the effective department for the request.

    Level 0 (global admin) can override to any department via query param.
    Level 1 (dept admin) is always scoped to their own department.
    """
    if department_override and user["role_level"] == 0:
        return department_override
    return user["department"]


def _assert_dept_scope(user: dict, target_department: str) -> None:
    """Raise 403 if the user cannot access the target department."""
    if not check_dept_scope(user, target_department):
        raise HTTPException(
            status_code=403,
            detail="You do not have access to this department",
        )


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------

class UserQuotaOverrideBody(BaseModel):
    max_workspaces: int | None = Field(None, ge=0)
    max_agents: int | None = Field(None, ge=0)
    max_mobs: int | None = Field(None, ge=0)
    max_deployed_systems: int | None = Field(None, ge=0)
    monthly_token_limit: int | None = Field(None, ge=0)


class DeptResourceBody(BaseModel):
    resource_type: str = Field(..., min_length=1)
    resource_id: str = Field(..., min_length=1)


class KnowledgeBaseCreateBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: str | None = None
    source_type: str = Field(..., min_length=1)
    source_config: dict | None = None


_KB_STATUSES = {"draft", "published", "archived"}


class KnowledgeBaseUpdateBody(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=255)
    description: str | None = None
    status: str | None = Field(
        None, description=f"One of: {sorted(_KB_STATUSES)}"
    )


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@router.get("/dashboard")
async def department_dashboard(
    department: str | None = Query(None, description="Override department (level 0 only)"),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Summary stats for the admin's department (or specified department for level 0)."""
    dept = _resolve_department(admin, department)
    _assert_dept_scope(admin, dept)

    # -- counts --
    counts = await session.execute(
        text(
            "SELECT"
            "  (SELECT COUNT(*) FROM identity.users WHERE department = :dept) AS user_count,"
            "  (SELECT COUNT(*) FROM agents.agents a"
            "    JOIN identity.users u ON a.user_id = u.id"
            "    WHERE u.department = :dept) AS total_agents,"
            "  (SELECT COUNT(*) FROM mobs.mobs m"
            "    JOIN identity.users u ON m.user_id = u.id"
            "    WHERE u.department = :dept) AS total_mobs,"
            "  (SELECT COUNT(*) FROM generator.system_proposals sp"
            "    JOIN workspaces.workspaces w ON sp.workspace_id = w.id"
            "    JOIN identity.users u ON w.user_id = u.id"
            "    WHERE u.department = :dept AND sp.status = 'deployed') AS active_systems"
        ),
        {"dept": dept},
    )
    row = counts.mappings().first()

    # -- top users by agent count --
    top_users_result = await session.execute(
        text(
            "SELECT u.id AS user_id, u.display_name, u.email, COUNT(a.id) AS usage_count"
            " FROM identity.users u"
            " LEFT JOIN agents.agents a ON a.user_id = u.id"
            " WHERE u.department = :dept"
            " GROUP BY u.id, u.display_name, u.email"
            " ORDER BY usage_count DESC"
            " LIMIT 5"
        ),
        {"dept": dept},
    )
    top_users = [dict(r) for r in top_users_result.mappings().all()]

    # -- department throttles --
    throttle_result = await session.execute(
        text(
            "SELECT max_agents, max_mobs, max_workspaces,"
            " max_deployed_systems, monthly_token_limit, max_knowledge_bases"
            " FROM governance.department_throttles"
            " WHERE department = :dept"
        ),
        {"dept": dept},
    )
    throttle_row = throttle_result.mappings().first()
    throttles = dict(throttle_row) if throttle_row else None

    return {
        "department": dept,
        "user_count": row["user_count"],
        "total_agents": row["total_agents"],
        "total_mobs": row["total_mobs"],
        "active_systems": row["active_systems"],
        "top_users": top_users,
        "throttles": throttles,
    }


# ---------------------------------------------------------------------------
# Users (department-scoped)
# ---------------------------------------------------------------------------

@router.get("/users")
async def list_dept_users(
    department: str | None = Query(None, description="Override department (level 0 only)"),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """List users belonging to the admin's department."""
    dept = _resolve_department(admin, department)
    _assert_dept_scope(admin, dept)

    result = await session.execute(
        text(
            "SELECT u.id, u.email, u.display_name, u.department, u.job_title, u.status,"
            " r.name AS role_name, r.level AS role_level,"
            " u.created_at, u.updated_at,"
            " qo.max_workspaces AS qo_max_workspaces,"
            " qo.max_agents AS qo_max_agents,"
            " qo.max_mobs AS qo_max_mobs,"
            " qo.max_deployed_systems AS qo_max_deployed_systems,"
            " qo.monthly_token_limit AS qo_monthly_token_limit,"
            " dt.max_workspaces AS dt_max_workspaces,"
            " dt.max_agents AS dt_max_agents,"
            " dt.max_mobs AS dt_max_mobs,"
            " dt.max_deployed_systems AS dt_max_deployed_systems,"
            " dt.monthly_token_limit AS dt_monthly_token_limit,"
            " qt.max_workspaces AS qt_max_workspaces,"
            " qt.max_agents AS qt_max_agents,"
            " qt.max_mobs_per_workspace AS qt_max_mobs,"
            " qt.max_deployed_systems AS qt_max_deployed_systems,"
            " qt.monthly_token_limit AS qt_monthly_token_limit,"
            " COALESCE(qu_ws.current_usage, 0) AS usage_workspaces,"
            " COALESCE(qu_ag.current_usage, 0) AS usage_agents,"
            " COALESCE(qu_mb.current_usage, 0) AS usage_mobs,"
            " COALESCE(qu_dp.current_usage, 0) AS usage_deployed,"
            " COALESCE(qu_tk.current_usage, 0) AS usage_tokens"
            " FROM identity.users u"
            " JOIN identity.roles r ON u.role_id = r.id"
            " LEFT JOIN identity.quota_templates qt ON r.quota_template_id = qt.id"
            " LEFT JOIN identity.user_quota_overrides qo ON qo.user_id = u.id"
            " LEFT JOIN governance.department_throttles dt ON dt.department = u.department"
            " LEFT JOIN identity.quota_usage qu_ws"
            "   ON qu_ws.user_id = u.id AND qu_ws.resource_type = 'workspaces'"
            " LEFT JOIN identity.quota_usage qu_ag"
            "   ON qu_ag.user_id = u.id AND qu_ag.resource_type = 'agents'"
            " LEFT JOIN identity.quota_usage qu_mb"
            "   ON qu_mb.user_id = u.id AND qu_mb.resource_type = 'mobs_per_workspace'"
            " LEFT JOIN identity.quota_usage qu_dp"
            "   ON qu_dp.user_id = u.id AND qu_dp.resource_type = 'deployed_systems'"
            " LEFT JOIN identity.quota_usage qu_tk"
            "   ON qu_tk.user_id = u.id AND qu_tk.resource_type = 'monthly_tokens'"
            " WHERE u.department = :dept"
            " ORDER BY u.display_name"
            " LIMIT :lim OFFSET :off"
        ),
        {"dept": dept, "lim": limit, "off": offset},
    )

    def _coalesce(*vals):
        for v in vals:
            if v is not None:
                return v
        return None

    users = [
        {
            "id": str(row["id"]),
            "email": row["email"],
            "display_name": row["display_name"],
            "department": row["department"],
            "job_title": row["job_title"],
            "status": row["status"],
            "role_name": row["role_name"],
            "role_level": row["role_level"],
            "quota_overrides": {
                "max_workspaces": _coalesce(row["qo_max_workspaces"], row["dt_max_workspaces"], row["qt_max_workspaces"]),
                "max_agents": _coalesce(row["qo_max_agents"], row["dt_max_agents"], row["qt_max_agents"]),
                "max_mobs": _coalesce(row["qo_max_mobs"], row["dt_max_mobs"], row["qt_max_mobs"]),
                "max_deployed_systems": _coalesce(row["qo_max_deployed_systems"], row["dt_max_deployed_systems"], row["qt_max_deployed_systems"]),
                "monthly_token_limit": _coalesce(row["qo_monthly_token_limit"], row["dt_monthly_token_limit"], row["qt_monthly_token_limit"]),
            },
            "quota_usage": {
                "workspaces": row["usage_workspaces"],
                "agents": row["usage_agents"],
                "mobs": row["usage_mobs"],
                "deployed_systems": row["usage_deployed"],
                "tokens_used": row["usage_tokens"],
            },
            "created_at": row["created_at"].isoformat() if row["created_at"] else "",
            "updated_at": row["updated_at"].isoformat() if row["updated_at"] else "",
        }
        for row in result.mappings()
    ]

    count_result = await session.execute(
        text("SELECT COUNT(*) AS total FROM identity.users WHERE department = :dept"),
        {"dept": dept},
    )
    total = count_result.scalar_one()
    return {"items": users, "total": total, "offset": offset, "limit": limit}


@router.put("/users/{user_id}/quotas")
async def override_user_quota(
    user_id: str,
    body: UserQuotaOverrideBody,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Override individual user quota. The user must belong to the admin's department."""
    # Verify user exists and belongs to the admin's department
    user_result = await session.execute(
        text("SELECT id, department FROM identity.users WHERE id = :uid"),
        {"uid": user_id},
    )
    target_user = user_result.mappings().first()
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")

    _assert_dept_scope(admin, target_user["department"])

    fields = body.model_dump(exclude_none=True)
    if not fields:
        raise HTTPException(status_code=400, detail="No fields to update")

    # Upsert into user_quota_overrides
    set_parts = ", ".join(f"{k} = EXCLUDED.{k}" for k in fields)
    col_names = ", ".join(fields.keys())
    placeholders = ", ".join(f":{k}" for k in fields.keys())

    await session.execute(
        text(
            f"INSERT INTO identity.user_quota_overrides (user_id, {col_names})"
            f" VALUES (:uid, {placeholders})"
            f" ON CONFLICT (user_id) DO UPDATE SET {set_parts}, updated_at = NOW()"
        ),
        {"uid": user_id, **fields},
    )
    await session.commit()
    return {"status": "ok", "user_id": user_id, "overrides": fields}


# ---------------------------------------------------------------------------
# Global catalog (read-only for dept admins)
# ---------------------------------------------------------------------------

@router.get("/catalog")
async def list_catalog_for_dept(
    resource_type: str | None = Query(None, description="Filter by resource type"),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Read-only view of the global authorized-resource catalog.

    Dept admins need this to see what resources are available to enable.
    Only active resources are returned.
    """
    if resource_type:
        result = await session.execute(
            text(
                "SELECT id, resource_type, resource_id, resource_name, description,"
                " category, created_at"
                " FROM governance.authorized_resources"
                " WHERE resource_type = :rt AND status = 'active'"
                " ORDER BY created_at DESC"
            ),
            {"rt": resource_type},
        )
    else:
        result = await session.execute(
            text(
                "SELECT id, resource_type, resource_id, resource_name, description,"
                " category, created_at"
                " FROM governance.authorized_resources"
                " WHERE status = 'active'"
                " ORDER BY created_at DESC"
            )
        )
    return [
        {
            "id": str(row["id"]),
            "resource_type": row["resource_type"],
            "resource_id": row["resource_id"],
            "resource_name": row["resource_name"],
            "description": row["description"],
            "category": row["category"],
            "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        }
        for row in result.mappings()
    ]


# ---------------------------------------------------------------------------
# Department resource selections
# ---------------------------------------------------------------------------

@router.get("/catalog/{catalog_id}")
async def get_catalog_resource_detail(
    catalog_id: str,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Get enriched detail for a single catalog resource.

    Joins the catalog entry with the source table (skills.skills, etc.)
    to return full metadata.
    """
    cat_r = await session.execute(
        text(
            "SELECT id, resource_type, resource_id, resource_name, description,"
            " category, authorized_by, status, created_at"
            " FROM governance.authorized_resources WHERE id = :cid"
        ),
        {"cid": catalog_id},
    )
    cat = cat_r.mappings().first()
    if not cat:
        raise HTTPException(status_code=404, detail="Catalog resource not found")

    base = {
        "id": str(cat["id"]),
        "resource_type": cat["resource_type"],
        "resource_id": cat["resource_id"],
        "resource_name": cat["resource_name"],
        "description": cat["description"],
        "category": cat["category"],
        "status": cat["status"],
        "created_at": cat["created_at"].isoformat() if cat["created_at"] else "",
    }

    # Enrich with source table data (only for UUID resource_ids)
    detail = {}
    rtype = cat["resource_type"]
    rid = cat["resource_id"]

    is_uuid = False
    try:
        uuid.UUID(rid)
        is_uuid = True
    except (ValueError, AttributeError):
        pass

    if is_uuid and rtype == "skill":
        try:
            sk_r = await session.execute(
                text(
                    "SELECT s.name, s.description, s.category, s.skill_type, s.source,"
                    " s.status, s.current_version_id, s.compatible_role_types,"
                    " sv.input_schema, sv.output_schema,"
                    " s.created_at, s.updated_at"
                    " FROM skills.skills s"
                    " LEFT JOIN skills.skill_versions sv ON sv.id = s.current_version_id"
                    " WHERE s.id = :sid"
                ),
                {"sid": rid},
            )
            sk = sk_r.mappings().first()
            if sk:
                detail = {
                    "skill_name": sk["name"],
                    "skill_description": sk["description"],
                    "skill_category": sk["category"],
                    "skill_type": str(sk["skill_type"]) if sk["skill_type"] else None,
                    "skill_source": str(sk["source"]) if sk["source"] else None,
                    "skill_status": str(sk["status"]) if sk["status"] else None,
                    "compatible_role_types": list(sk["compatible_role_types"]) if sk["compatible_role_types"] else [],
                    "input_schema": sk["input_schema"],
                    "output_schema": sk["output_schema"],
                    "current_version_id": str(sk["current_version_id"]) if sk["current_version_id"] else None,
                    "skill_created_at": sk["created_at"].isoformat() if sk["created_at"] else "",
                    "skill_updated_at": sk["updated_at"].isoformat() if sk["updated_at"] else "",
                }
        except Exception:
            pass
    elif rtype == "model":
        detail = {"model_id": rid}
    elif rtype == "mcp_server":
        detail = {"server_id": rid}

    return {**base, "detail": detail}


@router.get("/resources")
async def list_dept_resources(
    department: str | None = Query(None, description="Override department (level 0 only)"),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """List resources enabled for this department."""
    dept = _resolve_department(admin, department)
    _assert_dept_scope(admin, dept)

    result = await session.execute(
        text(
            "SELECT drs.id AS selection_id, drs.resource_type, drs.resource_id,"
            " drs.created_at, ar.id AS catalog_id, ar.resource_name, ar.description"
            " FROM governance.department_resource_selections drs"
            " JOIN governance.authorized_resources ar"
            "   ON ar.resource_type = drs.resource_type AND ar.resource_id = drs.resource_id"
            " WHERE drs.department = :dept"
            " ORDER BY drs.created_at DESC"
        ),
        {"dept": dept},
    )
    return [
        {
            "id": str(row["selection_id"]),
            "catalog_id": str(row["catalog_id"]),
            "resource_type": row["resource_type"],
            "resource_id": row["resource_id"],
            "resource_name": row["resource_name"],
            "description": row["description"],
            "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        }
        for row in result.mappings()
    ]


@router.post("/resources", status_code=201)
async def enable_dept_resource(
    body: DeptResourceBody,
    department: str | None = Query(None, description="Override department (level 0 only)"),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Enable a globally-authorized resource for this department."""
    dept = _resolve_department(admin, department)
    _assert_dept_scope(admin, dept)

    # Validate the resource exists in the global catalog
    check = await session.execute(
        text(
            "SELECT id FROM governance.authorized_resources"
            " WHERE resource_type = :rt AND resource_id = :rid"
        ),
        {"rt": body.resource_type, "rid": body.resource_id},
    )
    if not check.first():
        raise HTTPException(
            status_code=404,
            detail="Resource is not in the authorized catalog",
        )

    sel_id = str(uuid.uuid4())
    await session.execute(
        text(
            "INSERT INTO governance.department_resource_selections"
            " (id, department, resource_type, resource_id, selected_by)"
            " VALUES (:id, :dept, :rt, :rid, :by)"
        ),
        {"id": sel_id, "dept": dept, "rt": body.resource_type, "rid": body.resource_id, "by": admin["id"]},
    )
    await session.commit()
    return {
        "selection_id": sel_id,
        "department": dept,
        "resource_type": body.resource_type,
        "resource_id": body.resource_id,
    }


@router.delete("/resources/{selection_id}", status_code=204)
async def disable_dept_resource(
    selection_id: str,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Disable a resource for this department."""
    # Fetch the selection to verify dept scope
    sel = await session.execute(
        text(
            "SELECT department FROM governance.department_resource_selections WHERE id = :id"
        ),
        {"id": selection_id},
    )
    row = sel.mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Resource selection not found")

    _assert_dept_scope(admin, row["department"])

    await session.execute(
        text("DELETE FROM governance.department_resource_selections WHERE id = :id"),
        {"id": selection_id},
    )
    await session.commit()


# ---------------------------------------------------------------------------
# Department knowledge bases
# ---------------------------------------------------------------------------

@router.get("/knowledge-bases")
async def list_dept_knowledge_bases(
    department: str | None = Query(None, description="Override department (level 0 only)"),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """List knowledge bases for this department."""
    dept = _resolve_department(admin, department)
    _assert_dept_scope(admin, dept)

    result = await session.execute(
        text(
            "SELECT id, department, name, description, source_type, source_config,"
            " status, created_at, updated_at"
            " FROM governance.department_knowledge_bases"
            " WHERE department = :dept"
            " ORDER BY created_at DESC"
        ),
        {"dept": dept},
    )
    return [
        {
            "id": str(row["id"]),
            "department": row["department"],
            "name": row["name"],
            "description": row["description"],
            "source_type": row["source_type"],
            "source_config": row["source_config"],
            "status": row["status"],
            "created_at": row["created_at"].isoformat() if row["created_at"] else "",
            "updated_at": row["updated_at"].isoformat() if row["updated_at"] else "",
        }
        for row in result.mappings()
    ]


@router.post("/knowledge-bases", status_code=201)
async def create_dept_knowledge_base(
    body: KnowledgeBaseCreateBody,
    department: str | None = Query(None, description="Override department (level 0 only)"),
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Create a knowledge base for this department."""
    dept = _resolve_department(admin, department)
    _assert_dept_scope(admin, dept)

    kb_id = str(uuid.uuid4())
    await session.execute(
        text(
            "INSERT INTO governance.department_knowledge_bases"
            " (id, department, name, description, source_type, source_config, created_by)"
            " VALUES (:id, :dept, :name, :desc, :st, CAST(:sc AS jsonb), :cb)"
        ),
        {
            "id": kb_id,
            "dept": dept,
            "name": body.name,
            "desc": body.description,
            "st": body.source_type,
            "sc": json.dumps(body.source_config) if body.source_config else "{}",
            "cb": admin["id"],
        },
    )
    await session.commit()

    result = await session.execute(
        text(
            "SELECT id, department, name, description, source_type, source_config,"
            " status, created_at, updated_at"
            " FROM governance.department_knowledge_bases WHERE id = :id"
        ),
        {"id": kb_id},
    )
    row = result.mappings().first()
    return {
        "id": str(row["id"]),
        "department": row["department"],
        "name": row["name"],
        "description": row["description"],
        "source_type": row["source_type"],
        "source_config": row["source_config"],
        "status": row["status"],
        "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else "",
    }


@router.patch("/knowledge-bases/{kb_id}")
async def update_dept_knowledge_base(
    kb_id: str,
    body: KnowledgeBaseUpdateBody,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Update a department knowledge base (name, description, status)."""
    # Fetch to verify it exists and check dept scope
    existing = await session.execute(
        text(
            "SELECT department FROM governance.department_knowledge_bases WHERE id = :id"
        ),
        {"id": kb_id},
    )
    row = existing.mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Knowledge base not found")

    _assert_dept_scope(admin, row["department"])

    fields = body.model_dump(exclude_none=True)
    if not fields:
        raise HTTPException(status_code=400, detail="No fields to update")

    if "status" in fields and fields["status"] not in _KB_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status; must be one of {sorted(_KB_STATUSES)}",
        )

    set_clause = ", ".join(f"{k} = :{k}" for k in fields)
    await session.execute(
        text(
            f"UPDATE governance.department_knowledge_bases"
            f" SET {set_clause}, updated_at = NOW()"
            f" WHERE id = :kb_id"
        ),
        {"kb_id": kb_id, **fields},
    )
    await session.commit()

    result = await session.execute(
        text(
            "SELECT id, department, name, description, source_type, source_config,"
            " status, created_at, updated_at"
            " FROM governance.department_knowledge_bases WHERE id = :id"
        ),
        {"id": kb_id},
    )
    updated = result.mappings().first()
    return {
        "id": str(updated["id"]),
        "department": updated["department"],
        "name": updated["name"],
        "description": updated["description"],
        "source_type": updated["source_type"],
        "source_config": updated["source_config"],
        "status": updated["status"],
        "created_at": updated["created_at"].isoformat() if updated["created_at"] else "",
        "updated_at": updated["updated_at"].isoformat() if updated["updated_at"] else "",
    }


@router.delete("/knowledge-bases/{kb_id}", status_code=204)
async def delete_dept_knowledge_base(
    kb_id: str,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Delete a department knowledge base."""
    existing = await session.execute(
        text(
            "SELECT department FROM governance.department_knowledge_bases WHERE id = :id"
        ),
        {"id": kb_id},
    )
    row = existing.mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Knowledge base not found")

    _assert_dept_scope(admin, row["department"])

    await session.execute(
        text("DELETE FROM governance.department_knowledge_bases WHERE id = :id"),
        {"id": kb_id},
    )
    await session.commit()
