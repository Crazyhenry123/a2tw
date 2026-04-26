"""Global admin: department throttle & authorized resource catalog routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.dependencies import require_global_admin
from app.dependencies import get_session

router = APIRouter(prefix="/admin", tags=["admin-departments"])


# ---------------------------------------------------------------------------
# Request / response schemas
# ---------------------------------------------------------------------------

class DepartmentThrottleBody(BaseModel):
    max_agents: int = Field(50, ge=0)
    max_mobs: int = Field(20, ge=0)
    max_workspaces: int = Field(30, ge=0)
    max_deployed_systems: int = Field(10, ge=0)
    monthly_token_limit: int = Field(10_000_000, ge=0)
    max_knowledge_bases: int = Field(5, ge=0)


class AuthorizedResourceBody(BaseModel):
    resource_type: str = Field(..., min_length=1)
    resource_id: str = Field(..., min_length=1)
    resource_name: str = Field(..., min_length=1)
    description: str | None = None
    category: str | None = None
    source_metadata: dict | None = Field(
        default=None,
        description="Registry-specific metadata. For tools: { endpoint_config: { url, method, headers, auth_type } }.",
    )


# ---------------------------------------------------------------------------
# Department throttle endpoints
# ---------------------------------------------------------------------------

@router.get("/departments")
async def list_departments(
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    """List all departments with their throttle settings and user counts."""
    result = await session.execute(
        text(
            "SELECT d.name AS department,"
            " COALESCE(dt.max_agents, 0) AS max_agents,"
            " COALESCE(dt.max_mobs, 0) AS max_mobs,"
            " COALESCE(dt.max_workspaces, 0) AS max_workspaces,"
            " COALESCE(dt.max_deployed_systems, 0) AS max_deployed_systems,"
            " COALESCE(dt.monthly_token_limit, 0) AS monthly_token_limit,"
            " COALESCE(dt.max_knowledge_bases, 0) AS max_knowledge_bases,"
            " dt.created_at, dt.updated_at,"
            " COALESCE(uc.user_count, 0) AS user_count"
            " FROM identity.departments d"
            " LEFT JOIN governance.department_throttles dt ON dt.department = d.name"
            " LEFT JOIN ("
            "   SELECT department, COUNT(*) AS user_count"
            "   FROM identity.users"
            "   GROUP BY department"
            " ) uc ON uc.department = d.name"
            " ORDER BY d.name"
        )
    )
    return [
        {
            "id": row["department"],
            "name": row["department"],
            "max_agents": row["max_agents"],
            "max_mobs": row["max_mobs"],
            "max_workspaces": row["max_workspaces"],
            "max_deployed_systems": row["max_deployed_systems"],
            "monthly_token_limit": row["monthly_token_limit"],
            "max_knowledge_bases": row["max_knowledge_bases"],
            "user_count": row["user_count"],
            "created_at": row["created_at"].isoformat() if row["created_at"] else "",
            "updated_at": row["updated_at"].isoformat() if row["updated_at"] else "",
        }
        for row in result.mappings()
    ]


@router.put("/departments/{department}/throttles")
async def upsert_department_throttle(
    department: str,
    body: DepartmentThrottleBody,
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    """Create or update the throttle for a department."""
    await session.execute(
        text(
            "INSERT INTO governance.department_throttles"
            " (department, max_agents, max_mobs, max_workspaces,"
            "  max_deployed_systems, monthly_token_limit, max_knowledge_bases)"
            " VALUES (:dept, :ma, :mm, :mw, :mds, :mtl, :mkb)"
            " ON CONFLICT (department) DO UPDATE SET"
            "  max_agents = EXCLUDED.max_agents,"
            "  max_mobs = EXCLUDED.max_mobs,"
            "  max_workspaces = EXCLUDED.max_workspaces,"
            "  max_deployed_systems = EXCLUDED.max_deployed_systems,"
            "  monthly_token_limit = EXCLUDED.monthly_token_limit,"
            "  max_knowledge_bases = EXCLUDED.max_knowledge_bases,"
            "  updated_at = NOW()"
        ),
        {
            "dept": department,
            "ma": body.max_agents,
            "mm": body.max_mobs,
            "mw": body.max_workspaces,
            "mds": body.max_deployed_systems,
            "mtl": body.monthly_token_limit,
            "mkb": body.max_knowledge_bases,
        },
    )
    await session.commit()

    result = await session.execute(
        text(
            "SELECT department, max_agents, max_mobs, max_workspaces,"
            " max_deployed_systems, monthly_token_limit, max_knowledge_bases,"
            " created_at, updated_at"
            " FROM governance.department_throttles WHERE department = :dept"
        ),
        {"dept": department},
    )
    row = result.mappings().first()
    return {
        "department": row["department"],
        "max_agents": row["max_agents"],
        "max_mobs": row["max_mobs"],
        "max_workspaces": row["max_workspaces"],
        "max_deployed_systems": row["max_deployed_systems"],
        "monthly_token_limit": row["monthly_token_limit"],
        "max_knowledge_bases": row["max_knowledge_bases"],
        "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else "",
    }


@router.delete("/departments/{department}/throttles", status_code=204)
async def delete_department_throttle(
    department: str,
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    """Remove throttle for a department, resetting it to platform defaults."""
    result = await session.execute(
        text(
            "DELETE FROM governance.department_throttles WHERE department = :dept"
        ),
        {"dept": department},
    )
    await session.commit()
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Department throttle not found")


# ---------------------------------------------------------------------------
# Authorized resource catalog endpoints
# ---------------------------------------------------------------------------

@router.get("/catalog")
async def list_catalog(
    resource_type: str | None = Query(None, description="Filter by resource type"),
    category: str | None = Query(None, description="Filter by category"),
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    """List all globally authorized resources. Optional filter by resource_type and category."""
    query = (
        "SELECT id, resource_type, resource_id, resource_name, description,"
        " category, authorized_by, status, created_at"
        " FROM governance.authorized_resources WHERE 1=1"
    )
    params: dict = {}
    if resource_type:
        query += " AND resource_type = :rt"
        params["rt"] = resource_type
    if category:
        query += " AND category = :cat"
        params["cat"] = category
    query += " ORDER BY category, resource_type, resource_name"

    result = await session.execute(text(query), params)
    return [
        {
            "id": str(row["id"]),
            "resource_type": row["resource_type"],
            "resource_id": row["resource_id"],
            "resource_name": row["resource_name"],
            "description": row["description"],
            "category": row["category"],
            "authorized_by": str(row["authorized_by"]) if row["authorized_by"] else None,
            "status": row["status"],
            "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        }
        for row in result.mappings()
    ]


@router.post("/catalog", status_code=201)
async def authorize_resource(
    body: AuthorizedResourceBody,
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    """Authorize a resource for platform-wide use."""
    import json as _json
    res_id = str(uuid.uuid4())
    await session.execute(
        text(
            "INSERT INTO governance.authorized_resources"
            " (id, resource_type, resource_id, resource_name, description,"
            "  category, authorized_by, source_metadata)"
            " VALUES (:id, :rt, :rid, :rn, :desc, :cat, :ab,"
            "  CAST(:sm AS jsonb))"
        ),
        {
            "id": res_id,
            "rt": body.resource_type,
            "rid": body.resource_id,
            "rn": body.resource_name,
            "desc": body.description,
            "cat": body.category,
            "ab": admin["id"],
            "sm": _json.dumps(body.source_metadata or {}),
        },
    )
    await session.commit()

    result = await session.execute(
        text(
            "SELECT id, resource_type, resource_id, resource_name, description,"
            " category, authorized_by, created_at"
            " FROM governance.authorized_resources WHERE id = :id"
        ),
        {"id": res_id},
    )
    row = result.mappings().first()
    return {
        "id": str(row["id"]),
        "resource_type": row["resource_type"],
        "resource_id": row["resource_id"],
        "resource_name": row["resource_name"],
        "description": row["description"],
        "category": row["category"],
        "authorized_by": str(row["authorized_by"]) if row["authorized_by"] else None,
        "created_at": row["created_at"].isoformat() if row["created_at"] else "",
    }


@router.delete("/catalog/{resource_catalog_id}", status_code=204)
async def revoke_resource(
    resource_catalog_id: str,
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    """Revoke (delete) a globally authorized resource."""
    result = await session.execute(
        text(
            "DELETE FROM governance.authorized_resources WHERE id = :id"
        ),
        {"id": resource_catalog_id},
    )
    await session.commit()
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Authorized resource not found")


# ---------------------------------------------------------------------------
# Global Admin: Push resources to departments
# ---------------------------------------------------------------------------

class DeptResourcePush(BaseModel):
    resource_type: str
    resource_id: str


@router.post("/resources", status_code=201)
async def admin_push_resource_to_dept(
    body: DeptResourcePush,
    department: str = Query(..., description="Target department"),
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    """Global admin: enable a resource for a specific department."""
    # Validate resource exists in global catalog
    check = await session.execute(
        text(
            "SELECT id FROM governance.authorized_resources"
            " WHERE resource_type = :rt AND resource_id = :rid AND status = 'active'"
        ),
        {"rt": body.resource_type, "rid": body.resource_id},
    )
    if not check.first():
        raise HTTPException(status_code=404, detail="Resource not found in authorized catalog")

    sel_id = str(uuid.uuid4())
    try:
        await session.execute(
            text(
                "INSERT INTO governance.department_resource_selections"
                " (id, department, resource_type, resource_id, selected_by)"
                " VALUES (:id, :dept, :rt, :rid, :by)"
            ),
            {"id": sel_id, "dept": department, "rt": body.resource_type, "rid": body.resource_id, "by": admin["id"]},
        )
        await session.commit()
    except Exception:
        await session.rollback()
        raise HTTPException(status_code=409, detail="Resource already enabled for this department")

    return {"id": sel_id, "department": department, "resource_type": body.resource_type, "resource_id": body.resource_id}


# ---------------------------------------------------------------------------
# Skill / MCP inventory (browse what exists for import)
# ---------------------------------------------------------------------------

@router.get("/inventory")
async def list_inventory(
    resource_type: str | None = Query(None, description="Filter: 'skill' or 'mcp_server'"),
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    """List all published/approved skills (with category) available for catalog import.

    Returns items NOT yet in the authorized_resources catalog so the admin
    can pick which ones to import.
    """
    items: list[dict] = []

    if resource_type is None or resource_type == "skill":
        result = await session.execute(
            text(
                "SELECT s.id, s.name, s.description, s.category, s.skill_type,"
                " s.source, s.compatible_role_types,"
                " CASE WHEN ar.id IS NOT NULL THEN true ELSE false END AS in_catalog"
                " FROM skills.skills s"
                " LEFT JOIN governance.authorized_resources ar"
                "   ON ar.resource_type = 'skill' AND ar.resource_id = s.id::text"
                " WHERE s.status IN ('approved', 'published')"
                " ORDER BY s.category, s.name"
            )
        )
        for row in result.mappings():
            items.append({
                "resource_type": "skill",
                "resource_id": str(row["id"]),
                "resource_name": row["name"],
                "description": row["description"],
                "category": row["category"] or "general",
                "skill_type": row["skill_type"],
                "source": row["source"],
                "compatible_role_types": row["compatible_role_types"],
                "in_catalog": row["in_catalog"],
            })

    # MCP servers don't have a dedicated table yet, so return what's already
    # in the catalog for visibility (admin can still add new ones manually).
    if resource_type is None or resource_type == "mcp_server":
        result = await session.execute(
            text(
                "SELECT id, resource_id, resource_name, description, category"
                " FROM governance.authorized_resources"
                " WHERE resource_type = 'mcp_server'"
                " ORDER BY category, resource_name"
            )
        )
        for row in result.mappings():
            items.append({
                "resource_type": "mcp_server",
                "resource_id": row["resource_id"],
                "resource_name": row["resource_name"],
                "description": row["description"],
                "category": row["category"] or "integration",
                "in_catalog": True,
            })

    return items


# ---------------------------------------------------------------------------
# Bulk catalog import
# ---------------------------------------------------------------------------

class CatalogImportItem(BaseModel):
    resource_type: str = Field(..., min_length=1)
    resource_id: str = Field(..., min_length=1)
    resource_name: str = Field(..., min_length=1)
    description: str | None = None
    category: str | None = None
    source_metadata: dict | None = None


class CatalogImportBody(BaseModel):
    items: list[CatalogImportItem] = Field(..., min_length=1, max_length=200)


@router.post("/catalog/import", status_code=201)
async def bulk_import_to_catalog(
    body: CatalogImportBody,
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    """Import multiple resources into the authorized catalog at once."""
    import json as _json
    imported = []
    skipped = []
    for item in body.items:
        res_id = str(uuid.uuid4())
        try:
            await session.execute(
                text(
                    "INSERT INTO governance.authorized_resources"
                    " (id, resource_type, resource_id, resource_name, description,"
                    "  category, authorized_by, source_metadata)"
                    " VALUES (:id, :rt, :rid, :rn, :desc, :cat, :ab,"
                    "  CAST(:sm AS jsonb))"
                ),
                {
                    "id": res_id,
                    "rt": item.resource_type,
                    "rid": item.resource_id,
                    "rn": item.resource_name,
                    "desc": item.description,
                    "cat": item.category,
                    "ab": admin["id"],
                    "sm": _json.dumps(item.source_metadata or {}),
                },
            )
            imported.append({"id": res_id, "resource_id": item.resource_id, "resource_name": item.resource_name})
        except Exception:
            await session.rollback()
            # Re-begin for next items — duplicate, skip it
            skipped.append(item.resource_id)
            continue

    await session.commit()
    return {"imported": len(imported), "skipped": len(skipped), "items": imported, "skipped_ids": skipped}


# ---------------------------------------------------------------------------
# Batch push to departments
# ---------------------------------------------------------------------------

class BatchPushBody(BaseModel):
    catalog_ids: list[str] = Field(..., min_length=1, description="authorized_resources.id values")
    departments: list[str] = Field(..., min_length=1, description="Department names")


@router.post("/resources/batch", status_code=201)
async def batch_push_to_departments(
    body: BatchPushBody,
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    """Push multiple catalog resources to multiple departments at once."""
    # Resolve catalog entries
    placeholders = ", ".join(f":cid{i}" for i in range(len(body.catalog_ids)))
    params = {f"cid{i}": cid for i, cid in enumerate(body.catalog_ids)}
    result = await session.execute(
        text(
            f"SELECT id, resource_type, resource_id FROM governance.authorized_resources"
            f" WHERE id IN ({placeholders}) AND status = 'active'"
        ),
        params,
    )
    catalog_rows = [dict(r) for r in result.mappings()]

    if not catalog_rows:
        raise HTTPException(status_code=404, detail="No matching active catalog resources found")

    created = 0
    skipped = 0
    for dept in body.departments:
        for row in catalog_rows:
            sel_id = str(uuid.uuid4())
            try:
                await session.execute(
                    text(
                        "INSERT INTO governance.department_resource_selections"
                        " (id, department, resource_type, resource_id, selected_by)"
                        " VALUES (:id, :dept, :rt, :rid, :by)"
                        " ON CONFLICT (department, resource_type, resource_id) DO NOTHING"
                    ),
                    {
                        "id": sel_id,
                        "dept": dept,
                        "rt": row["resource_type"],
                        "rid": row["resource_id"],
                        "by": admin["id"],
                    },
                )
                created += 1
            except Exception:
                skipped += 1

    await session.commit()
    return {
        "created": created,
        "skipped": skipped,
        "departments": body.departments,
        "resources": len(catalog_rows),
    }


# ---------------------------------------------------------------------------
# Push by category
# ---------------------------------------------------------------------------

class CategoryPushBody(BaseModel):
    category: str = Field(..., min_length=1)
    departments: list[str] = Field(..., min_length=1)
    resource_type: str | None = None


@router.post("/resources/push-category", status_code=201)
async def push_category_to_departments(
    body: CategoryPushBody,
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    """Push all catalog resources in a category to selected departments."""
    query = (
        "SELECT id, resource_type, resource_id FROM governance.authorized_resources"
        " WHERE category = :cat AND status = 'active'"
    )
    params: dict = {"cat": body.category}
    if body.resource_type:
        query += " AND resource_type = :rt"
        params["rt"] = body.resource_type

    result = await session.execute(text(query), params)
    catalog_rows = [dict(r) for r in result.mappings()]

    if not catalog_rows:
        raise HTTPException(status_code=404, detail=f"No active resources in category '{body.category}'")

    created = 0
    for dept in body.departments:
        for row in catalog_rows:
            sel_id = str(uuid.uuid4())
            await session.execute(
                text(
                    "INSERT INTO governance.department_resource_selections"
                    " (id, department, resource_type, resource_id, selected_by)"
                    " VALUES (:id, :dept, :rt, :rid, :by)"
                    " ON CONFLICT (department, resource_type, resource_id) DO NOTHING"
                ),
                {
                    "id": sel_id,
                    "dept": dept,
                    "rt": row["resource_type"],
                    "rid": row["resource_id"],
                    "by": admin["id"],
                },
            )
            created += 1

    await session.commit()
    return {
        "category": body.category,
        "resources_pushed": len(catalog_rows),
        "departments": body.departments,
        "selections_created": created,
    }
