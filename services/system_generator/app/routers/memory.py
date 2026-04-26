"""Memory CRUD API endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from app.dependencies import get_session, get_current_user, get_redis
from app.services.memory_manager import MemoryManager

router = APIRouter(prefix="/memory", tags=["memory"])


@router.get("")
async def list_memories(
    scope: str = Query("global", description="global or workspace"),
    workspace_id: str | None = Query(None),
    category: str | None = Query(None),
    limit: int = Query(50, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
):
    mgr = MemoryManager(session, redis)
    wid = workspace_id if scope == "workspace" else None
    memories = await mgr.list_memories(user["id"], wid, category, limit)
    usage = await mgr.get_usage(user["id"], wid)
    return {"memories": memories, "usage": usage}


@router.delete("/{memory_id}")
async def delete_memory(
    memory_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    mgr = MemoryManager(session)
    deleted = await mgr.delete_memory(user["id"], memory_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Memory not found")
    return {"deleted": True}


@router.delete("")
async def clear_memories(
    scope: str = Query("global"),
    workspace_id: str | None = Query(None),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    mgr = MemoryManager(session)
    wid = workspace_id if scope == "workspace" else None
    count = await mgr.clear_memories(user["id"], wid)
    return {"cleared": count}


# ── Admin: Department-level memory quotas ──

@router.get("/admin/quotas")
async def list_memory_quotas(
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    if user.get("role_level", 99) > 1:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Admin access required")
    result = await session.execute(text(
        "SELECT department, global_memory_limit_bytes, workspace_memory_limit_bytes, updated_at"
        " FROM generator.memory_quotas ORDER BY department"
    ))
    return {"quotas": [dict(r) for r in result.mappings()]}


@router.put("/admin/quotas/{department}")
async def set_memory_quota(
    department: str,
    body: dict,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    if user.get("role_level", 99) > 1:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Admin access required")

    global_limit = body.get("global_memory_limit_bytes", 100 * 1024 * 1024)
    ws_limit = body.get("workspace_memory_limit_bytes", 10 * 1024 * 1024)

    await session.execute(text(
        "INSERT INTO generator.memory_quotas (department, global_memory_limit_bytes, workspace_memory_limit_bytes)"
        " VALUES (:dept, :gl, :wl)"
        " ON CONFLICT (department) DO UPDATE SET"
        " global_memory_limit_bytes = :gl, workspace_memory_limit_bytes = :wl, updated_at = NOW()"
    ), {"dept": department, "gl": global_limit, "wl": ws_limit})
    await session.commit()
    return {"department": department, "global_memory_limit_bytes": global_limit, "workspace_memory_limit_bytes": ws_limit}


@router.delete("/admin/quotas/{department}")
async def delete_memory_quota(
    department: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    if user.get("role_level", 99) > 1:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Admin access required")
    await session.execute(text(
        "DELETE FROM generator.memory_quotas WHERE department = :dept"
    ), {"dept": department})
    await session.commit()
    return {"deleted": department}
