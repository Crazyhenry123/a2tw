"""Unit tests for catalog_tiers.split_by_tier + apply_cross_source_boost."""

from a2tw_common.clients.catalog_tiers import (
    apply_cross_source_boost,
    load_caps_from_env,
    pins_to_set,
    split_by_tier,
)


def _mcp(source: str, name: str, stars: int = 0, **extra) -> dict:
    item = {
        "source_registry": source,
        "name": name,
        "stars": stars,
    }
    item.update(extra)
    return item


class TestSplitByTier:
    def test_vendor_blessed_source_all_tier1(self):
        items = [_mcp("awslabs_mcp", f"awslabs-{i}", stars=0) for i in range(10)]
        caps = {"awslabs_mcp": None}
        t1, t2 = split_by_tier(items, pins=set(), exclusions=set(), caps=caps)
        assert len(t1) == 10
        assert t2 == []
        assert all(i["tier"] == 1 for i in t1)

    def test_capped_source_keeps_top_n_by_popularity(self):
        items = [_mcp("smithery", f"s{i}", stars=i) for i in range(10)]
        caps = {"smithery": 3}
        t1, t2 = split_by_tier(items, pins=set(), exclusions=set(), caps=caps)
        assert len(t1) == 3
        assert len(t2) == 7
        # Top 3 = stars 9, 8, 7 — highest first.
        assert [i["stars"] for i in t1] == [9, 8, 7]

    def test_pin_overrides_cap(self):
        items = [_mcp("smithery", f"s{i}", stars=i) for i in range(10)]
        pins = pins_to_set([{"source": "smithery", "name": "s0"}])
        caps = {"smithery": 3}
        t1, t2 = split_by_tier(items, pins=pins, exclusions=set(), caps=caps)
        names = {i["name"] for i in t1}
        assert "s0" in names  # pinned item forced in despite low stars
        assert all(i.get("pinned") for i in t1 if i["name"] == "s0")

    def test_exclusion_drops_entirely(self):
        items = [_mcp("npm", "good"), _mcp("npm", "bad")]
        exclusions = pins_to_set([{"source": "npm", "name": "bad"}])
        caps = {"npm": 10}
        t1, t2 = split_by_tier(items, pins=set(), exclusions=exclusions, caps=caps)
        all_names = {i["name"] for i in t1 + t2}
        assert "bad" not in all_names
        assert "good" in all_names

    def test_promotion_force_tier1_honored(self):
        items = [
            _mcp("smithery", f"s{i}", stars=i, promotion_force_tier1=(i == 0))
            for i in range(10)
        ]
        caps = {"smithery": 3}
        t1, _ = split_by_tier(items, pins=set(), exclusions=set(), caps=caps)
        assert "s0" in {i["name"] for i in t1}

    def test_unknown_source_defaults_to_unlimited(self):
        items = [_mcp("some_new_source", f"x{i}") for i in range(5)]
        t1, t2 = split_by_tier(items, pins=set(), exclusions=set(), caps={})
        # No cap entry → defaults to None → all Tier 1.
        assert len(t1) == 5
        assert t2 == []


class TestCrossSourceBoost:
    def test_boost_merges_and_drops_donor(self):
        items = [
            _mcp("smithery", "github", stars=50),
            _mcp("pulsemcp", "github", stars=1000),
            _mcp("pulsemcp", "orphan", stars=200),
        ]
        result = apply_cross_source_boost(items, donor_source="pulsemcp")
        # smithery github gets the 1000-visitor boost.
        smithery = next(i for i in result if i["source_registry"] == "smithery")
        assert smithery["stars"] == 1050
        # pulsemcp github dropped.
        pulsemcp_names = [
            i["name"] for i in result if i["source_registry"] == "pulsemcp"
        ]
        assert "github" not in pulsemcp_names
        # pulsemcp orphan survives (no non-donor match).
        assert "orphan" in pulsemcp_names

    def test_boost_is_idempotent(self):
        items = [
            _mcp("smithery", "dup", stars=10),
            _mcp("pulsemcp", "dup", stars=5),
        ]
        once = apply_cross_source_boost(list(items), "pulsemcp")
        twice = apply_cross_source_boost(list(once), "pulsemcp")
        smithery = next(i for i in twice if i["source_registry"] == "smithery")
        assert smithery["stars"] == 15  # boost not re-applied


class TestLoadCapsFromEnv:
    def test_defaults_when_unset(self, monkeypatch):
        monkeypatch.delenv("A2TW_CATALOG_TIER1_CAPS", raising=False)
        caps = load_caps_from_env({"smithery": 100})
        assert caps == {"smithery": 100}

    def test_env_overrides(self, monkeypatch):
        monkeypatch.setenv("A2TW_CATALOG_TIER1_CAPS", '{"smithery": 25}')
        caps = load_caps_from_env({"smithery": 100, "npm": 150})
        assert caps["smithery"] == 25
        assert caps["npm"] == 150

    def test_malformed_env_falls_back(self, monkeypatch):
        monkeypatch.setenv("A2TW_CATALOG_TIER1_CAPS", "not-json")
        caps = load_caps_from_env({"smithery": 100})
        assert caps == {"smithery": 100}
