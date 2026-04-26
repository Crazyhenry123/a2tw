"""Skill catalog routes — browse agent skills from multiple sources.

Sources: Anthropic official, curated GitHub community SKILL.md repos,
everything-claude-code, GitHub search.
"""

import json

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.dependencies import get_current_user, get_redis, require_admin
from app.services.skill_catalog import SkillCatalogService

router = APIRouter(prefix="/resources/skills", tags=["skill-catalog"])


class SkillSelectionBody(BaseModel):
    item_id: str = Field(..., min_length=1, max_length=512)


@router.post("/sync", status_code=200)
async def sync_catalog(
    source: str | None = Query(None, description="If provided, only sync this source (anthropic, github_community, github_search)"),
    user: dict = Depends(require_admin),
    redis=Depends(get_redis),
):
    """Incrementally sync skills. Admin only. Diffs vs cache, returns added/updated/removed."""
    svc = SkillCatalogService(redis)
    return await svc.sync(source=source)


@router.get("/sync-status")
async def sync_status(
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
):
    """Return last-synced timestamps (global + per source) and cached counts."""
    svc = SkillCatalogService(redis)
    return await svc.get_sync_status()


@router.get("")
async def browse_skills(
    q: str = Query("", description="Search query"),
    category: str | None = Query(None),
    source: str | None = Query(None, description="Filter by source: anthropic, github_community, github_search"),
    limit: int = Query(50, le=200),
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
):
    """Browse available skills with search, category, and source filter."""
    svc = SkillCatalogService(redis)
    skills = await svc.search(query=q, category=category, source=source, limit=limit)
    return {"skills": skills, "total": len(skills)}


@router.get("/categories")
async def get_categories(
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
):
    svc = SkillCatalogService(redis)
    return await svc.get_categories()


@router.get("/search-stream")
async def search_stream(
    q: str = Query(..., min_length=1, max_length=200),
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
):
    """Live skill catalog search streamed via SSE (mirror of MCP route)."""
    svc = SkillCatalogService(redis)

    async def gen():
        async for evt in svc.stream_search(q):
            name = evt.get("event", "message")
            data = evt.get("data", {})
            if name == "heartbeat":
                yield ": heartbeat\n\n"
                continue
            yield f"event: {name}\ndata: {json.dumps(data)}\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "X-Accel-Buffering": "no",
            "Cache-Control": "no-cache",
        },
    )


@router.post("/selections", status_code=204)
async def record_selection(
    body: SkillSelectionBody,
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
):
    """Record a user selection for promotion counter (fire-and-forget)."""
    svc = SkillCatalogService(redis)
    await svc.record_selection(body.item_id)
    return


@router.get("/{skill_id:path}")
async def get_skill_detail(
    skill_id: str,
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
):
    # ``:path`` so ids/names containing slashes (e.g. community repos whose
    # name is ``skills/design-sprint`` or id is
    # ``community:wondelai/skills/design-sprint``) round-trip correctly
    # instead of 404-ing at the router layer.
    svc = SkillCatalogService(redis)
    skill = await svc.get_skill(skill_id)
    if not skill:
        raise HTTPException(status_code=404, detail="Skill not found")
    return skill
