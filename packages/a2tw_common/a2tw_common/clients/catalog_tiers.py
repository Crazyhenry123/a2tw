"""Tier-split logic shared by MCP and Skill catalog services.

Pure logic — no network, no Redis. Unit-testable in isolation.

Tier 1 is the hot browse surface: vendor-blessed sources unfiltered, plus the
top-N of capped sources by popularity, plus any pinned items.  Tier 2 is the
long tail — persisted in a separate on-demand cache with TTL and surfaced only
when the user actively searches for something not in Tier 1.
"""

from __future__ import annotations

import json
import logging
import os
from typing import Iterable

logger = logging.getLogger(__name__)

# Caps default to None (unlimited) for vendor-blessed sources, integer top-N
# for noisy ones.  Override via A2TW_CATALOG_TIER1_CAPS JSON env var.
DEFAULT_MCP_CAPS: dict[str, int | None] = {
    "official": None,
    "mcp_servers_readme": None,
    "awslabs_mcp": None,
    "pypi": None,
    "smithery": 100,
    "npm": 150,
    "pulsemcp": 200,
}

DEFAULT_SKILL_CAPS: dict[str, int | None] = {
    "anthropic": None,
    "everything_claude_code": None,
    "github_community": 50,
    "github_search": 200,
}


def load_caps_from_env(defaults: dict[str, int | None]) -> dict[str, int | None]:
    """Merge A2TW_CATALOG_TIER1_CAPS JSON onto defaults.

    Invalid JSON → warn + return defaults unchanged.
    """
    raw = os.environ.get("A2TW_CATALOG_TIER1_CAPS", "").strip()
    if not raw:
        return dict(defaults)
    try:
        overrides = json.loads(raw)
        if not isinstance(overrides, dict):
            raise ValueError("not a dict")
    except Exception:
        logger.warning("A2TW_CATALOG_TIER1_CAPS not valid JSON; using defaults")
        return dict(defaults)
    merged = dict(defaults)
    for k, v in overrides.items():
        if v is None or isinstance(v, int):
            merged[k] = v
    return merged


def _pin_key(source: str, name: str) -> tuple[str, str]:
    return (source, name.lower())


def split_by_tier(
    items: list[dict],
    pins: set[tuple[str, str]],
    exclusions: set[tuple[str, str]],
    caps: dict[str, int | None],
    popularity_key: str = "stars",
) -> tuple[list[dict], list[dict]]:
    """Return (tier1, tier2). Stamps item["tier"] and item["pinned"] in place.

    Rules (applied in order):
      - Exclusions dropped entirely.
      - Items with item["promotion_force_tier1"] = True go to Tier 1.
      - Pins always Tier 1.
      - Source with cap=None → all items Tier 1 (vendor-blessed).
      - Source with integer cap → top-N by popularity_key to Tier 1; rest Tier 2.
    """
    tier1: list[dict] = []
    tier2: list[dict] = []

    # Group by source after dropping exclusions and separating forced items.
    by_source: dict[str, list[dict]] = {}
    for item in items:
        source = item.get("source_registry") or item.get("source") or ""
        name = str(item.get("name", ""))
        key = _pin_key(source, name)

        if key in exclusions:
            continue

        pinned = key in pins
        forced = bool(item.get("promotion_force_tier1"))
        item["pinned"] = pinned

        if pinned or forced:
            item["tier"] = 1
            tier1.append(item)
            continue

        by_source.setdefault(source, []).append(item)

    for source, group in by_source.items():
        cap = caps.get(source)
        if cap is None:
            for item in group:
                item["tier"] = 1
                tier1.append(item)
            continue
        # Sort by popularity (desc) with stable fallback on name.
        ranked = sorted(
            group,
            key=lambda it: (-int(it.get(popularity_key) or 0), str(it.get("name", ""))),
        )
        for item in ranked[:cap]:
            item["tier"] = 1
            tier1.append(item)
        for item in ranked[cap:]:
            item["tier"] = 2
            tier2.append(item)

    return tier1, tier2


def apply_cross_source_boost(
    items: list[dict],
    donor_source: str,
    popularity_key: str = "stars",
    donor_key: str = "stars",
) -> list[dict]:
    """Fold popularity signal from donor_source entries into same-named items
    in other sources, then drop the donor entries.

    Example: PulseMCP reports visitorsEstimate for an MCP that also has a
    Smithery or Official record — add the donor value to the existing item's
    stars and remove the duplicate donor row.
    """
    donor_by_name: dict[str, dict] = {}
    for item in items:
        if item.get("source_registry") == donor_source:
            donor_by_name[str(item.get("name", "")).lower()] = item

    if not donor_by_name:
        return items

    boosted_keys: set[str] = set()
    for item in items:
        if item.get("source_registry") == donor_source:
            continue
        name_key = str(item.get("name", "")).lower()
        donor = donor_by_name.get(name_key)
        if donor is None or name_key in boosted_keys:
            continue
        try:
            item[popularity_key] = int(item.get(popularity_key) or 0) + int(
                donor.get(donor_key) or 0
            )
        except (TypeError, ValueError):
            pass
        boosted_keys.add(name_key)

    return [
        it
        for it in items
        if not (
            it.get("source_registry") == donor_source
            and str(it.get("name", "")).lower() in boosted_keys
        )
    ]


def pins_to_set(entries: Iterable[dict]) -> set[tuple[str, str]]:
    """Resilient to malformed entries: non-dicts and missing keys are skipped."""
    result: set[tuple[str, str]] = set()
    for e in entries or []:
        if not isinstance(e, dict):
            continue
        source = e.get("source")
        name = e.get("name")
        if source and name:
            result.add(_pin_key(str(source), str(name)))
    return result
