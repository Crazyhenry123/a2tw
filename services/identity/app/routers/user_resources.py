"""User-facing resource catalog — shows what's available to the current user."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_session

router = APIRouter(prefix="/profile/resources", tags=["user-resources"])


@router.get("/catalog")
async def get_user_resource_catalog(
    resource_type: str | None = Query(None, description="Filter by type: skill, mcp_server, tool, model, knowledge_base"),
    user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Return all resources available to the current user.

    Merges the global authorized catalog with department-level selections
    so the user can see what's been provisioned for them and what's active.
    """
    dept = user.get("department")
    params: dict = {"dept": dept}

    type_filter = ""
    if resource_type:
        type_filter = " AND ar.resource_type = :rtype"
        params["rtype"] = resource_type

    # Global catalog items with department assignment status
    result = await session.execute(
        text(
            "SELECT"
            "  ar.id AS catalog_id,"
            "  ar.resource_type,"
            "  ar.resource_id,"
            "  ar.resource_name,"
            "  ar.description,"
            "  ar.category,"
            "  ar.status AS catalog_status,"
            "  CASE WHEN drs.id IS NOT NULL THEN true ELSE false END AS dept_enabled,"
            "  drs.created_at AS dept_enabled_at"
            " FROM governance.authorized_resources ar"
            " LEFT JOIN governance.department_resource_selections drs"
            "   ON drs.resource_type = ar.resource_type"
            "   AND drs.resource_id = ar.resource_id"
            "   AND drs.department = :dept"
            " WHERE ar.status = 'active'"
            f"{type_filter}"
            " ORDER BY ar.resource_type, ar.resource_name"
        ),
        params,
    )
    rows = result.mappings().all()

    items = [
        {
            "catalog_id": str(r["catalog_id"]),
            "resource_type": r["resource_type"],
            "resource_id": r["resource_id"],
            "resource_name": r["resource_name"],
            "description": r["description"],
            "category": r["category"],
            "catalog_status": r["catalog_status"],
            "dept_enabled": r["dept_enabled"],
            "dept_enabled_at": r["dept_enabled_at"].isoformat() if r["dept_enabled_at"] else None,
        }
        for r in rows
    ]

    # Merge published department knowledge bases into the catalog
    if not resource_type or resource_type == "knowledge_base":
        kb_result = await session.execute(
            text(
                "SELECT id, name, description, source_type, status, created_at"
                " FROM governance.department_knowledge_bases"
                " WHERE department = :dept AND status = 'published'"
                " ORDER BY name"
            ),
            {"dept": dept},
        )
        for kb in kb_result.mappings():
            items.append({
                "catalog_id": str(kb["id"]),
                "resource_type": "knowledge_base",
                "resource_id": str(kb["id"]),
                "resource_name": kb["name"],
                "description": kb["description"] or "",
                "category": kb["source_type"] or "knowledge_base",
                "catalog_status": "active",
                "dept_enabled": True,
                "dept_enabled_at": kb["created_at"].isoformat() if kb["created_at"] else None,
            })

    # Summary counts
    total = len(items)
    enabled = sum(1 for i in items if i["dept_enabled"])

    return {
        "department": dept,
        "total": total,
        "enabled": enabled,
        "items": items,
    }


@router.get("/catalog/{catalog_id}")
async def get_catalog_resource_detail(
    catalog_id: str,
    user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Get detail for a catalog resource. Available to all authenticated users (read-only)."""
    result = await session.execute(
        text(
            "SELECT id, resource_type, resource_id, resource_name, description,"
            " category, status, created_at"
            " FROM governance.authorized_resources WHERE id = :cid"
        ),
        {"cid": catalog_id},
    )
    cat = result.mappings().first()
    if not cat:
        raise HTTPException(status_code=404, detail="Resource not found")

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

    # Try to enrich with source table data (only for UUID-format resource_ids)
    detail = {}
    rtype = cat["resource_type"]
    rid = cat["resource_id"]
    try:
        import uuid as _uuid
        _uuid.UUID(rid)  # Validate it's a UUID
        is_uuid = True
    except (ValueError, AttributeError):
        is_uuid = False

    if is_uuid and rtype == "skill":
        try:
            sk_r = await session.execute(
                text(
                    "SELECT s.name, s.description, s.category, s.skill_type, s.source, s.status"
                    " FROM skills.skills s WHERE s.id = :sid"
                ),
                {"sid": rid},
            )
            sk = sk_r.mappings().first()
            if sk:
                detail = {
                    "skill_name": sk["name"],
                    "skill_type": str(sk["skill_type"]) if sk["skill_type"] else None,
                    "skill_source": str(sk["source"]) if sk["source"] else None,
                }
        except Exception:
            pass

    base["detail"] = detail
    return base


@router.get("/knowledge-bases")
async def get_user_knowledge_bases(
    user: dict = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    """Return published knowledge bases for the user's department."""
    dept = user.get("department")

    result = await session.execute(
        text(
            "SELECT id, department, name, description, source_type,"
            " source_config, status, created_at, updated_at"
            " FROM governance.department_knowledge_bases"
            " WHERE department = :dept AND status = 'published'"
            " ORDER BY name"
        ),
        {"dept": dept},
    )
    rows = result.mappings().all()

    items = [
        {
            "id": str(r["id"]),
            "name": r["name"],
            "description": r["description"],
            "source_type": r["source_type"],
            "status": r["status"],
            "created_at": r["created_at"].isoformat() if r["created_at"] else "",
            "updated_at": r["updated_at"].isoformat() if r["updated_at"] else "",
        }
        for r in rows
    ]

    return {"department": dept, "total": len(items), "items": items}
