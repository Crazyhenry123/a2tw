"""Unit tests for skill_catalog tier + promotion + everything-claude-code wiring."""

import json
import os
import sys

import fakeredis.aioredis
import pytest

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
    from app.services.skill_catalog import SkillCatalogService

    svc = SkillCatalogService(redis)
    monkeypatch.setenv("A2TW_CATALOG_PINS_PATH", "/nonexistent/pins.yaml")
    return svc


class TestEverythingClaudeCodeWiring:
    def test_source_is_registered(self):
        from app.services.skill_catalog import ALL_SKILL_SOURCES

        assert "everything_claude_code" in ALL_SKILL_SOURCES

    def test_source_group_maps_repo(self):
        from app.services.skill_catalog import _source_group

        assert (
            _source_group("github:pcoulbourne/everything-claude-code")
            == "everything_claude_code"
        )
        # Unknown repo still falls through to github_search.
        assert _source_group("github:someone/else") == "github_search"


class TestSkillLoadCacheMigration:
    @pytest.mark.asyncio
    async def test_v2_blob_gets_tier_and_pinned_defaults(self, service, redis):
        from app.services.skill_catalog import CACHE_KEY

        blob = {
            "items": [
                {
                    "id": "anthropic:brand-guidelines",
                    "name": "brand-guidelines",
                    "display_name": "brand-guidelines",
                    "description": "",
                    "source": "anthropic/skills",
                    "category": "creative",
                }
            ],
            "per_source": {},
            "last_synced_at": None,
            "version": 2,
        }
        await redis.set(CACHE_KEY, json.dumps(blob))
        cache = await service._load_cache()
        assert cache["version"] == 3
        assert cache["items"][0]["tier"] == 1
        assert cache["items"][0]["pinned"] is False


class TestSkillPromotionAndOnDemand:
    @pytest.mark.asyncio
    async def test_record_selection_increments(self, service, redis):
        await service.record_selection("anthropic:webapp-testing")
        assert int(
            await redis.zscore("a2tw:skills:promotion_counts", "anthropic:webapp-testing")
        ) == 1

    @pytest.mark.asyncio
    async def test_consume_promotions_returns_and_clears(self, service, redis):
        await redis.zincrby(
            "a2tw:skills:promotion_counts", 4, "anthropic:doc-coauthoring"
        )
        promoted = await service._consume_promotions()
        assert promoted == {"anthropic:doc-coauthoring"}
        assert (
            await redis.zscore(
                "a2tw:skills:promotion_counts", "anthropic:doc-coauthoring"
            )
            is None
        )

    @pytest.mark.asyncio
    async def test_on_demand_roundtrip(self, service):
        await service._write_on_demand(
            [
                {
                    "id": "anthropic:x",
                    "name": "x",
                    "source": "anthropic/skills",
                    "description": "",
                    "display_name": "X",
                }
            ]
        )
        got = await service._read_on_demand_items()
        assert got and got[0]["id"] == "anthropic:x"
