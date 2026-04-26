"""MCP Server catalog routes — browse, sync, detail, live SSE search,
user-selection recording for the promotion counter.

Sources: Official MCP Registry, Smithery, npm, PyPI, mcp/servers README,
awslabs/mcp, PulseMCP.
"""

import json

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.dependencies import get_current_user, get_redis, require_admin
from app.services.mcp_catalog import MCPCatalogService

router = APIRouter(prefix="/resources/mcp-servers", tags=["mcp-servers"])


class SelectionBody(BaseModel):
    item_id: str = Field(..., min_length=1, max_length=512)


@router.post("/sync", status_code=200)
async def sync_catalog(
    limit: int = Query(200, le=500),
    source: str | None = Query(None, description="If provided, only sync this source (official, smithery, npm, pypi)"),
    user: dict = Depends(require_admin),
    redis=Depends(get_redis),
):
    """Incrementally sync MCP servers. Admin only. Diffs vs cache, returns added/updated/removed."""
    svc = MCPCatalogService(redis)
    return await svc.sync(limit=limit, source=source)


@router.get("/sync-status")
async def sync_status(
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
):
    """Return last-synced timestamps (global + per source) and cached counts."""
    svc = MCPCatalogService(redis)
    return await svc.get_sync_status()


@router.get("")
async def browse_servers(
    q: str = Query("", description="Search query"),
    category: str | None = Query(None),
    source: str | None = Query(None, description="Filter by source: official, smithery, npm, pypi"),
    limit: int = Query(50, le=200),
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
):
    """Browse cached MCP servers with search, category, and source filter."""
    svc = MCPCatalogService(redis)
    servers = await svc.search(query=q, category=category, limit=limit)
    if source:
        servers = [s for s in servers if s.get("source_registry", "").lower() == source.lower()]
    return {"servers": servers, "total": len(servers)}


@router.get("/categories")
async def get_categories(
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
):
    """Get available MCP server categories."""
    svc = MCPCatalogService(redis)
    return await svc.get_categories()


@router.get("/detail")
async def get_server_detail(
    id: str = Query(..., description="Server ID, name, or display name"),
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
):
    """Get full MCP server detail with tool schemas."""
    svc = MCPCatalogService(redis)
    server = await svc.get_server(id)
    if not server:
        raise HTTPException(status_code=404, detail="MCP server not found")
    return server


@router.get("/search-stream")
async def search_stream(
    q: str = Query(..., min_length=1, max_length=200),
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
):
    """Live multi-registry search streamed via Server-Sent Events.

    Emits ``cached`` first (immediate Tier 1 hits), then one ``source`` event
    per registry as it responds, ``heartbeat`` every 15s to survive ALB idle
    timeout, and finally ``done``.  Hard cap is 45s (under ALB's 60s).
    """
    svc = MCPCatalogService(redis)

    async def gen():
        async for evt in svc.stream_search(q):
            name = evt.get("event", "message")
            data = evt.get("data", {})
            if name == "heartbeat":
                # Comment-only line is a valid keepalive per SSE spec.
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
    body: SelectionBody,
    user: dict = Depends(get_current_user),
    redis=Depends(get_redis),
):
    """Record a user selection of an MCP server.

    Hits the Redis promotion ZSET; items ≥ threshold auto-promote to Tier 1
    on the next sync.  Fire-and-forget from the frontend.
    """
    svc = MCPCatalogService(redis)
    await svc.record_selection(body.item_id)
    return
