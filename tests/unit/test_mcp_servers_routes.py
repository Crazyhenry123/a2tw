"""Focused tests for the MCP server route layer — SSE + selections.

Uses FastAPI dependency overrides to bypass auth and inject a fakeredis.
"""

import json
import os
import sys

import fakeredis.aioredis
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

_SVC = os.path.join(
    os.path.dirname(__file__), "..", "..", "services", "credential"
)
if _SVC not in sys.path:
    sys.path.insert(0, _SVC)


@pytest.fixture
def app(monkeypatch):
    from app.dependencies import get_current_user, get_redis
    from app.routers.mcp_servers import router

    fake = fakeredis.aioredis.FakeRedis()

    async def _user():
        return {"id": "user-1", "role_level": 0}

    async def _redis():
        return fake

    a = FastAPI()
    a.include_router(router, prefix="/api/v1")
    a.dependency_overrides[get_current_user] = _user
    a.dependency_overrides[get_redis] = _redis
    # Force stream_search to not hit the network by pointing ALL_SOURCES at [].
    from app.services import mcp_catalog

    # Stub the MCP client fetch to keep stream_search offline.
    async def _noop_fetch(self, source, query="", limit=100):
        return []

    monkeypatch.setattr(
        "a2tw_common.clients.mcp_registry.MCPRegistryClient.fetch_source",
        _noop_fetch,
    )
    return a, fake


class TestSelectionsRoute:
    def test_records_selection(self, app):
        a, fake = app
        client = TestClient(a)
        resp = client.post(
            "/api/v1/resources/mcp-servers/selections",
            json={"item_id": "npm:foo"},
        )
        assert resp.status_code == 204

    def test_rejects_missing_id(self, app):
        a, _ = app
        client = TestClient(a)
        resp = client.post(
            "/api/v1/resources/mcp-servers/selections",
            json={"item_id": ""},
        )
        assert resp.status_code == 422


class TestSearchStreamRoute:
    def test_sse_content_type_and_headers(self, app):
        a, _ = app
        client = TestClient(a)
        with client.stream(
            "GET", "/api/v1/resources/mcp-servers/search-stream?q=abc"
        ) as resp:
            assert resp.status_code == 200
            ctype = resp.headers.get("content-type", "")
            assert ctype.startswith("text/event-stream")
            assert resp.headers.get("x-accel-buffering") == "no"
            assert resp.headers.get("cache-control") == "no-cache"

    def test_sse_emits_cached_and_done(self, app):
        a, fake = app
        # Seed Tier 1 so "cached" event contains something predictable.
        import asyncio

        from app.services.mcp_catalog import CACHE_KEY

        asyncio.new_event_loop().run_until_complete(
            fake.set(
                CACHE_KEY,
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "npm:abc",
                                "name": "abc",
                                "display_name": "Abc",
                                "description": "",
                                "source_registry": "npm",
                                "categories": [],
                                "tier": 1,
                                "pinned": False,
                            }
                        ],
                        "per_source": {},
                        "last_synced_at": "2026-04-24T00:00:00Z",
                        "version": 3,
                    }
                ),
            )
        )
        client = TestClient(a)
        with client.stream(
            "GET", "/api/v1/resources/mcp-servers/search-stream?q=abc"
        ) as resp:
            text = "".join(resp.iter_text())
        assert "event: cached" in text
        assert "event: done" in text
