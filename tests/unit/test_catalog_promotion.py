"""Unit tests for promotion + on-demand cache behavior in MCPCatalogService.

Uses fakeredis to simulate the Redis backing store.  We don't exercise the
live registry fetchers — those are unit-tested separately (test_mcp_registry).
"""

import json
import os
import sys

import fakeredis.aioredis
import pytest

# Make services/credential importable for tests that need the service class.
_SVC = os.path.join(
    os.path.dirname(__file__), "..", "..", "services", "credential"
)
if _SVC not in sys.path:
    sys.path.insert(0, _SVC)


@pytest.fixture
def redis():
    return fakeredis.aioredis.FakeRedis()


@pytest.fixture
def service(redis, monkeypatch):
    from app.services.mcp_catalog import MCPCatalogService

    svc = MCPCatalogService(redis)

    # No-op the live registry client; tests drive _fetch_source via patches.
    async def _no_fetch(source: str, per_source_limit: int):
        return []

    monkeypatch.setattr(svc, "_fetch_source", _no_fetch)
    # Disable pins so tests can assert popularity-based tiering cleanly.
    monkeypatch.setenv("A2TW_CATALOG_PINS_PATH", "/nonexistent/pins.yaml")
    return svc


class TestRecordSelection:
    @pytest.mark.asyncio
    async def test_increments_zset(self, service, redis):
        await service.record_selection("npm:foo")
        await service.record_selection("npm:foo")
        score = await redis.zscore("a2tw:mcp:promotion_counts", "npm:foo")
        assert int(score) == 2

    @pytest.mark.asyncio
    async def test_empty_id_is_noop(self, service, redis):
        await service.record_selection("")
        cards = await redis.zcard("a2tw:mcp:promotion_counts")
        assert cards == 0


class TestConsumePromotions:
    @pytest.mark.asyncio
    async def test_returns_only_above_threshold_and_clears(self, service, redis):
        await redis.zincrby("a2tw:mcp:promotion_counts", 5, "npm:hot")
        await redis.zincrby("a2tw:mcp:promotion_counts", 1, "npm:cold")
        promoted = await service._consume_promotions()
        assert promoted == {"npm:hot"}
        # Consumed id removed; sub-threshold survives.
        assert await redis.zscore("a2tw:mcp:promotion_counts", "npm:hot") is None
        assert int(await redis.zscore("a2tw:mcp:promotion_counts", "npm:cold")) == 1


class TestOnDemandRoundtrip:
    @pytest.mark.asyncio
    async def test_write_and_read(self, service, redis):
        items = [
            {"id": "npm:a", "name": "a", "source_registry": "npm"},
            {"id": "npm:b", "name": "b", "source_registry": "npm"},
        ]
        await service._write_on_demand(items)
        got = await service._read_on_demand_items()
        by_id = {i["id"]: i for i in got}
        assert set(by_id) == {"npm:a", "npm:b"}
        # TTL sentinels set
        assert await redis.get("a2tw:mcp:on_demand_ttl:npm:a") is not None

    @pytest.mark.asyncio
    async def test_reap_drops_expired_sentinel(self, service, redis):
        await service._write_on_demand(
            [{"id": "npm:x", "name": "x", "source_registry": "npm"}]
        )
        # Simulate TTL expiry by deleting the sentinel.
        await redis.delete("a2tw:mcp:on_demand_ttl:npm:x")
        await service._reap_expired_on_demand()
        got = await service._read_on_demand_items()
        assert got == []


class TestLoadCacheMigration:
    @pytest.mark.asyncio
    async def test_v2_blob_gets_tier_and_pinned_defaults(self, service, redis):
        from app.services.mcp_catalog import CACHE_KEY

        blob = {
            "items": [{"id": "npm:x", "name": "x", "source_registry": "npm"}],
            "per_source": {},
            "last_synced_at": None,
            "version": 2,
        }
        await redis.set(CACHE_KEY, json.dumps(blob))
        cache = await service._load_cache()
        assert cache["version"] == 3
        assert cache["items"][0]["tier"] == 1
        assert cache["items"][0]["pinned"] is False

    @pytest.mark.asyncio
    async def test_v1_bare_list_migrates(self, service, redis):
        from app.services.mcp_catalog import CACHE_KEY

        await redis.set(
            CACHE_KEY,
            json.dumps([{"id": "npm:x", "name": "x", "source_registry": "npm"}]),
        )
        cache = await service._load_cache()
        assert cache["version"] == 3
        assert cache["items"][0]["tier"] == 1


class TestRecordSelectionCap:
    @pytest.mark.asyncio
    async def test_cap_applied_above_threshold(self, service, redis):
        # PROMOTION_THRESHOLD = 3, cap = 6. After 10 record_selection calls
        # the stored score must be clamped at 6.
        for _ in range(10):
            await service.record_selection("npm:spam")
        score = float(await redis.zscore("a2tw:mcp:promotion_counts", "npm:spam"))
        assert score <= 6  # 2× threshold


class TestStreamSearchEmitsSourceEvents:
    @pytest.mark.asyncio
    async def test_source_events_yielded(self, service, monkeypatch):
        """Stub fetch_source to return 1 item from 'smithery', rest empty.

        Verifies the generator emits a `source` event with the returned item
        AND writes it to the on-demand hash for the next plain search() call.
        """
        import json as _json

        async def fake_fetch(source: str, query: str = "", limit: int = 100):
            if source == "smithery":
                return [
                    {
                        "id": "smithery:example",
                        "name": "example",
                        "display_name": "Example",
                        "description": "hit on query",
                        "source_registry": "smithery",
                        "categories": [],
                        "stars": 100,
                    }
                ]
            return []

        monkeypatch.setattr(service._client, "fetch_source", fake_fetch)

        events = []
        async for evt in service.stream_search("example"):
            events.append(evt)

        names = [e["event"] for e in events]
        assert "cached" in names
        assert "source" in names
        assert names[-1] == "done"

        # The emitted item should have been written to on-demand cache.
        stored = await service._read_on_demand_items()
        assert any(i["id"] == "smithery:example" for i in stored)


class TestSearchMergesOnDemand:
    @pytest.mark.asyncio
    async def test_on_demand_appears_when_tier1_thin(self, service, redis):
        from app.services.mcp_catalog import CACHE_KEY

        # Tier 1 has one unrelated match.
        await redis.set(
            CACHE_KEY,
            json.dumps(
                {
                    "items": [
                        {
                            "id": "npm:foo",
                            "name": "foo",
                            "display_name": "Foo",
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
        # On-demand has the target.
        await service._write_on_demand(
            [
                {
                    "id": "pypi:bar",
                    "name": "bar",
                    "display_name": "Bar",
                    "description": "",
                    "source_registry": "pypi",
                    "categories": [],
                    "tier": 2,
                    "pinned": False,
                }
            ]
        )
        hits = await service.search(query="bar")
        names = [h["name"] for h in hits]
        assert "bar" in names

    @pytest.mark.asyncio
    async def test_no_on_demand_merge_when_cache_satisfies(self, service, redis):
        from app.services.mcp_catalog import CACHE_KEY

        many = [
            {
                "id": f"npm:match{i}",
                "name": f"match{i}",
                "display_name": "Match",
                "description": "",
                "source_registry": "npm",
                "categories": [],
                "tier": 1,
                "pinned": False,
            }
            for i in range(6)
        ]
        await redis.set(
            CACHE_KEY,
            json.dumps(
                {
                    "items": many,
                    "per_source": {},
                    "last_synced_at": "2026-04-24T00:00:00Z",
                    "version": 3,
                }
            ),
        )
        await service._write_on_demand(
            [
                {
                    "id": "pypi:match-od",
                    "name": "match-od",
                    "display_name": "Match OD",
                    "description": "",
                    "source_registry": "pypi",
                    "categories": [],
                    "tier": 2,
                    "pinned": False,
                }
            ]
        )
        hits = await service.search(query="match")
        names = {h["name"] for h in hits}
        # >=5 tier1 matches already — on-demand should NOT be pulled in.
        assert "match-od" not in names
