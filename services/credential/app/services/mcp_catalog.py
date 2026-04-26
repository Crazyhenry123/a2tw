"""MCP Server catalog — sync from registries, cache in Redis, browse.

Two-tier cache layout:
  - Tier 1 (hot) at ``a2tw:mcp:catalog`` — vendor-blessed + top-N per capped
    source + pinned entries. Same JSON shape as before, items now carry
    ``tier`` and ``pinned`` fields.
  - Tier 2 (on-demand) at ``a2tw:mcp:catalog:on_demand`` — hash keyed by
    item id, populated by live SSE search.  Each item has a companion
    ``a2tw:mcp:on_demand_ttl:<id>`` sentinel set with 24h TTL; reaped lazily.
  - Promotion counter at ``a2tw:mcp:promotion_counts`` (ZSET).  When a user
    selects an on-demand item ≥ PROMOTION_THRESHOLD times, the next sync
    force-promotes it into Tier 1.

Sync diffs against the existing cache by `id` and reports
{added, updated, removed, tier1_count, tier2_count, promoted_this_sync}.
When `source` is supplied, only that sub-source is refreshed and other
sources are preserved.
"""

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, AsyncIterator

from fastapi import HTTPException

from a2tw_common.clients.catalog_tiers import (
    DEFAULT_MCP_CAPS,
    apply_cross_source_boost,
    load_caps_from_env,
    split_by_tier,
)
from a2tw_common.clients.mcp_registry import ALL_SOURCES, MCPRegistryClient

from app.services.catalog_pins import load_pins

logger = logging.getLogger(__name__)

CACHE_KEY = "a2tw:mcp:catalog"
LOCK_KEY = "a2tw:mcp:catalog:lock"
LOCK_TTL = 120  # seconds; longer than slowest sync
CACHE_TTL = 7 * 24 * 3600  # 7d safety net; sync is explicit
CACHE_VERSION = 3

ON_DEMAND_KEY = "a2tw:mcp:catalog:on_demand"
ON_DEMAND_TTL_KEY_PREFIX = "a2tw:mcp:on_demand_ttl:"
ON_DEMAND_ITEM_TTL = 86400  # 24h
PROMOTION_ZSET = "a2tw:mcp:promotion_counts"
PROMOTION_THRESHOLD = 3

# Upper bound on how long an SSE stream_search() may stay open. ALB default
# idle timeout is 60s, so we close earlier and emit heartbeats in the meantime.
SSE_MAX_SECONDS = 45
SSE_HEARTBEAT_SECONDS = 15


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _item_fingerprint(item: dict) -> str:
    """Stable hash of fields that matter for change detection."""
    keys = ("name", "display_name", "description", "transport", "endpoint_url",
            "install_command", "repository_url", "stars", "verified", "icon_url", "tool_count")
    return "|".join(str(item.get(k, "")) for k in keys)


class MCPCatalogService:
    def __init__(self, redis):
        self.redis = redis
        self._client = MCPRegistryClient()

    async def _load_cache(self) -> dict:
        raw = await self.redis.get(CACHE_KEY)
        if not raw:
            return {"items": [], "last_synced_at": None, "per_source": {}, "version": CACHE_VERSION}
        try:
            data = json.loads(raw)
        except Exception:
            return {"items": [], "last_synced_at": None, "per_source": {}, "version": CACHE_VERSION}
        # Migrate from v1 (bare list)
        if isinstance(data, list):
            data = {"items": data, "last_synced_at": None, "per_source": {}}
        data.setdefault("items", [])
        data.setdefault("per_source", {})
        data.setdefault("last_synced_at", None)
        prior_version = int(data.get("version") or 0)
        # v2 → v3: stamp tier/pinned defaults so existing items stay visible
        # in the hot set until the next sync re-shuffles them.
        if prior_version < 3:
            for item in data["items"]:
                item.setdefault("tier", 1)
                item.setdefault("pinned", False)
        data["version"] = CACHE_VERSION
        return data

    async def _save_cache(self, cache: dict) -> None:
        await self.redis.setex(CACHE_KEY, CACHE_TTL, json.dumps(cache))

    async def _items(self) -> list[dict]:
        cache = await self._load_cache()
        return cache["items"]

    async def _fetch_source(self, source: str, per_source_limit: int) -> list[dict]:
        """Fetch a single sub-source. Returns [] on failure."""
        return await self._client.fetch_source(source, "", per_source_limit)

    @asynccontextmanager
    async def _sync_lock(self):
        """Serialize concurrent syncs via Redis SETNX. Raises 409 if locked."""
        acquired = await self.redis.set(LOCK_KEY, _now_iso(), nx=True, ex=LOCK_TTL)
        if not acquired:
            raise HTTPException(status_code=409, detail="Sync already in progress")
        try:
            yield
        finally:
            try:
                await self.redis.delete(LOCK_KEY)
            except Exception:
                logger.warning("Failed to release MCP sync lock", exc_info=True)

    async def sync(self, limit: int = 200, source: str | None = None) -> dict:
        """Incremental sync.

        Fetches one source (or all in parallel), diffs against the cached items,
        and persists the merged result. Returns added/updated/removed counts.
        Serialized via Redis lock to prevent racing writes.
        """
        async with self._sync_lock():
            return await self._sync_unlocked(limit=limit, source=source)

    async def _consume_promotions(self) -> set[str]:
        """Pop item ids whose selection count has reached the threshold.

        Returns the set of ids to force into Tier 1 this sync. Entries are
        removed from the zset atomically, so a given item only rides the
        promotion once per threshold crossing.
        """
        try:
            due = await self.redis.zrangebyscore(
                PROMOTION_ZSET, PROMOTION_THRESHOLD, "+inf"
            )
            if not due:
                return set()
            ids = {x.decode() if isinstance(x, bytes) else x for x in due}
            if ids:
                await self.redis.zrem(PROMOTION_ZSET, *ids)
            return ids
        except Exception:
            logger.warning("Promotion ZSET read failed", exc_info=True)
            return set()

    async def _write_on_demand(self, items: list[dict]) -> None:
        if not items:
            return
        pipe = self.redis.pipeline()
        for item in items:
            iid = item.get("id")
            if not iid:
                continue
            pipe.hset(ON_DEMAND_KEY, iid, json.dumps(item))
            pipe.setex(f"{ON_DEMAND_TTL_KEY_PREFIX}{iid}", ON_DEMAND_ITEM_TTL, "1")
        try:
            await pipe.execute()
        except Exception:
            logger.warning("On-demand write failed", exc_info=True)

    async def _reap_expired_on_demand(self) -> None:
        """Drop hash entries whose TTL sentinel has expired. Best-effort.

        Pipelines all sentinel GETs into a single round-trip so search()
        latency stays flat as the on-demand hash grows.
        """
        try:
            raw = await self.redis.hkeys(ON_DEMAND_KEY)
            if not raw:
                return
            ids = [k.decode() if isinstance(k, bytes) else k for k in raw]
            pipe = self.redis.pipeline()
            for iid in ids:
                pipe.get(f"{ON_DEMAND_TTL_KEY_PREFIX}{iid}")
            sentinels = await pipe.execute()
            expired = [iid for iid, alive in zip(ids, sentinels) if not alive]
            if expired:
                await self.redis.hdel(ON_DEMAND_KEY, *expired)
        except Exception:
            logger.warning("On-demand reap failed", exc_info=True)

    async def _read_on_demand_items(self) -> list[dict]:
        try:
            raw = await self.redis.hgetall(ON_DEMAND_KEY)
        except Exception:
            return []
        items: list[dict] = []
        for _k, v in raw.items():
            try:
                items.append(json.loads(v.decode() if isinstance(v, bytes) else v))
            except Exception:
                continue
        return items

    async def record_selection(self, item_id: str) -> None:
        """Increment the promotion counter for an item id.

        Called from the routes layer when a user picks an MCP.  Caps the
        score at 2× threshold to prevent unbounded growth from a malicious
        client spamming POST /selections — past the threshold the item is
        already promotion-bound, further increments add no signal.
        """
        if not item_id:
            return
        try:
            new_score = await self.redis.zincrby(PROMOTION_ZSET, 1, item_id)
            cap = PROMOTION_THRESHOLD * 2
            if new_score is not None and float(new_score) > cap:
                # ZADD XX + numeric score is not atomic with the incr above,
                # but this is purely a ceiling on the gaming surface; best-effort.
                await self.redis.zadd(PROMOTION_ZSET, {item_id: cap})
        except Exception:
            logger.warning("record_selection failed for %s", item_id, exc_info=True)

    async def _sync_unlocked(self, limit: int, source: str | None) -> dict:
        started = time.monotonic()
        cache = await self._load_cache()
        existing_by_id: dict[str, dict] = {item["id"]: item for item in cache["items"] if item.get("id")}

        sources = [source] if source else list(ALL_SOURCES)
        per_source_limit = max(limit // max(len(sources), 1), 50)

        promotion_ids = await self._consume_promotions()
        pins, exclusions = load_pins("mcp")
        caps = load_caps_from_env(DEFAULT_MCP_CAPS)

        fetched_per_source: dict[str, list[dict]] = {}
        results = await asyncio.gather(
            *[self._fetch_source(s, per_source_limit) for s in sources],
            return_exceptions=True,
        )
        # Track which sources had a transient failure so we preserve their old items
        failed_sources: set[str] = set()
        for s, res in zip(sources, results):
            prev_count = sum(
                1 for item in cache["items"] if item.get("source_registry") == s
            )
            if isinstance(res, Exception):
                logger.warning("Fetch from source %s failed: %s", s, res)
                fetched_per_source[s] = []
                if prev_count > 0:
                    failed_sources.add(s)
            else:
                fetched_per_source[s] = res
                # Empty response when we had data = treat as transient upstream failure
                if not res and prev_count > 0:
                    logger.warning(
                        "Source %s returned 0 items but cache had %d; preserving cached items",
                        s, prev_count,
                    )
                    failed_sources.add(s)

        # Deduplicate within the freshly fetched batch
        fresh_items: list[dict] = []
        seen_keys: set[str] = set()
        for s in sources:
            for item in fetched_per_source[s]:
                key = f"{item.get('source_registry', s)}:{item.get('name', '').lower()}"
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                fresh_items.append(item)

        # Build final item list: start from cached items, replace/drop items that
        # belong to the synced sources, then add fresh items. Sources that failed
        # this round retain their prior items.
        synced_sources = set(sources)
        replaced_sources = synced_sources - failed_sources
        carried_items = [
            item for item in cache["items"]
            if item.get("source_registry") not in replaced_sources
        ]
        merged_by_id: dict[str, dict] = {item["id"]: item for item in carried_items if item.get("id")}

        added = 0
        updated = 0
        for item in fresh_items:
            iid = item.get("id")
            if not iid:
                continue
            prev = existing_by_id.get(iid)
            if prev is None:
                added += 1
            elif _item_fingerprint(prev) != _item_fingerprint(item):
                updated += 1
            merged_by_id[iid] = item

        # Removed: items in the REPLACED sources (not failed ones) that were in the
        # old cache but not in the fresh batch.
        old_ids_in_replaced = {
            item["id"] for item in cache["items"]
            if item.get("source_registry") in replaced_sources and item.get("id")
        }
        fresh_ids = {item.get("id") for item in fresh_items if item.get("id")}
        removed = len(old_ids_in_replaced - fresh_ids)

        merged_items = list(merged_by_id.values())

        # Fold PulseMCP visitorsEstimate into same-named items in other
        # sources, then drop the duplicate pulsemcp row.
        merged_items = apply_cross_source_boost(merged_items, donor_source="pulsemcp")

        # Apply promotion flags before tier split so the pure-logic splitter
        # sees them.
        promoted_this_sync: list[str] = []
        if promotion_ids:
            for item in merged_items:
                if item.get("id") in promotion_ids:
                    item["promotion_force_tier1"] = True
                    promoted_this_sync.append(item["id"])

        tier1_items, tier2_items = split_by_tier(
            merged_items, pins=pins, exclusions=exclusions, caps=caps
        )
        # Cleanup transient flag so it doesn't leak into responses.
        for item in tier1_items:
            item.pop("promotion_force_tier1", None)
        for item in tier2_items:
            item.pop("promotion_force_tier1", None)

        # Update per-source metadata; failed sources keep their prior timestamp
        per_source_meta = dict(cache.get("per_source", {}))
        now = _now_iso()
        for s in sources:
            src_items = [i for i in tier1_items if i.get("source_registry") == s]
            prev_meta = per_source_meta.get(s, {})
            per_source_meta[s] = {
                "last_synced_at": prev_meta.get("last_synced_at") if s in failed_sources else now,
                "last_attempted_at": now,
                "last_status": "failed" if s in failed_sources else "ok",
                "count": len(src_items),
                "item_ids": [i.get("id") for i in src_items if i.get("id")],
            }

        cache = {
            "items": tier1_items,
            "last_synced_at": now,
            "per_source": per_source_meta,
            "version": CACHE_VERSION,
        }
        await self._save_cache(cache)
        await self._write_on_demand(tier2_items)

        elapsed_ms = int((time.monotonic() - started) * 1000)
        breakdown = {s: len(fetched_per_source[s]) for s in sources}
        logger.info(
            "MCP sync: sources=%s added=%d updated=%d removed=%d tier1=%d tier2=%d elapsed=%dms",
            sources, added, updated, removed, len(tier1_items), len(tier2_items), elapsed_ms,
        )
        return {
            "synced": len(fresh_items),
            "total": len(tier1_items),
            "tier1_count": len(tier1_items),
            "tier2_count": len(tier2_items),
            "promoted_this_sync": promoted_this_sync,
            "added": added,
            "updated": updated,
            "removed": removed,
            "sources": sources,
            "breakdown": breakdown,
            "last_synced_at": now,
            "elapsed_ms": elapsed_ms,
        }

    async def get_sync_status(self) -> dict:
        cache = await self._load_cache()
        per_source = cache.get("per_source", {}) or {}
        try:
            tier2_count = int(await self.redis.hlen(ON_DEMAND_KEY) or 0)
        except Exception:
            tier2_count = 0
        return {
            "last_synced_at": cache.get("last_synced_at"),
            "total": len(cache.get("items", [])),
            "tier1_count": len(cache.get("items", [])),
            "tier2_count": tier2_count,
            "sources": [
                {
                    "source": s,
                    "last_synced_at": meta.get("last_synced_at"),
                    "last_attempted_at": meta.get("last_attempted_at"),
                    "last_status": meta.get("last_status", "ok"),
                    "count": meta.get("count", 0),
                }
                for s, meta in per_source.items()
            ],
            "all_sources": list(ALL_SOURCES),
        }

    async def _ensure_populated(self, max_wait: float = 30.0) -> list[dict]:
        """Return cached items; trigger a sync if cache is cold.

        If another sync is already in progress (409), wait for it to finish
        rather than returning [] prematurely — otherwise concurrent first-load
        requests all see an empty catalog while the winning sync is still running.
        """
        servers = await self._items()
        if servers:
            return servers
        try:
            await self.sync()
        except HTTPException as e:
            if e.status_code != 409:
                raise
            # Another request is syncing; poll the cache until it lands.
            deadline = time.monotonic() + max_wait
            while time.monotonic() < deadline:
                await asyncio.sleep(0.5)
                servers = await self._items()
                if servers:
                    return servers
                lock_still_held = await self.redis.get(LOCK_KEY)
                if not lock_still_held:
                    # Winner finished or crashed; one more read and bail
                    return await self._items()
        except Exception:
            logger.warning("Cold-cache auto-sync failed", exc_info=True)
        return await self._items()

    @staticmethod
    def _filter(items: list[dict], query: str, category: str | None) -> list[dict]:
        results = items
        if query:
            q = query.lower()
            results = [
                s
                for s in results
                if q in s.get("name", "").lower()
                or q in s.get("description", "").lower()
                or q in s.get("display_name", "").lower()
            ]
        if category:
            cat = category.lower()
            results = [
                s
                for s in results
                if cat in [c.lower() for c in s.get("categories", [])]
                or cat in s.get("description", "").lower()
            ]
        return results

    async def search(
        self,
        query: str = "",
        category: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Search cached MCP servers. Auto-syncs if cache is cold.

        Falls through to the on-demand cache when Tier 1 yields fewer than 5
        matches and the user supplied a query — gives warm-cache recency to
        items the live SSE search recently fetched.
        """
        servers = await self._ensure_populated()
        if not servers and not query:
            return []

        # Lazy reap expired on-demand entries on every search call.
        await self._reap_expired_on_demand()

        results = self._filter(servers, query, category)
        if query and len(results) < 5:
            on_demand = await self._read_on_demand_items()
            existing_ids = {r.get("id") for r in results}
            extra = [
                i
                for i in self._filter(on_demand, query, category)
                if i.get("id") not in existing_ids
            ]
            results.extend(extra)

        return results[:limit]

    async def stream_search(
        self, query: str
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield SSE-shaped events for a live search.

        Each event is a dict ``{"event": str, "data": {...}}``.  The caller
        is responsible for serialising to ``text/event-stream`` framing.
        """
        deadline = time.monotonic() + SSE_MAX_SECONDS
        cached = self._filter(await self._items(), query, category=None)
        yield {"event": "cached", "data": {"count": len(cached), "items": cached[:25]}}

        seen_ids: set[str] = {c.get("id") for c in cached if c.get("id")}
        new_items: list[dict] = []

        async def fetch(source: str) -> tuple[str, list[dict]]:
            try:
                items = await self._client.fetch_source(source, query=query, limit=50)
                return source, items
            except Exception:
                logger.warning("stream_search fetch %s failed", source, exc_info=True)
                return source, []

        heartbeat_interval = SSE_HEARTBEAT_SECONDS
        last_heartbeat = time.monotonic()
        tasks = [asyncio.create_task(fetch(s)) for s in ALL_SOURCES]

        try:
            while tasks:
                remaining = max(0.1, deadline - time.monotonic())
                done, pending = await asyncio.wait(
                    tasks,
                    timeout=min(remaining, heartbeat_interval),
                    return_when=asyncio.FIRST_COMPLETED,
                )
                tasks = list(pending)

                # Heartbeat if nothing completed this interval.
                if not done and time.monotonic() - last_heartbeat >= heartbeat_interval:
                    yield {"event": "heartbeat", "data": {}}
                    last_heartbeat = time.monotonic()

                for t in done:
                    source, items = await t
                    for item in items:
                        item["tier"] = 2
                        item["pinned"] = False
                    fresh = [i for i in items if i.get("id") not in seen_ids]
                    for i in fresh:
                        seen_ids.add(i.get("id"))
                    new_items.extend(fresh)
                    yield {
                        "event": "source",
                        "data": {"source": source, "count": len(fresh), "items": fresh},
                    }
                    last_heartbeat = time.monotonic()

                if time.monotonic() >= deadline:
                    break

            await self._write_on_demand(new_items)
        finally:
            for t in tasks:
                t.cancel()
            # Await cancellation so httpx connections close cleanly.
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)

        yield {"event": "done", "data": {"total_new": len(new_items)}}

    async def get_server(self, server_id: str) -> dict | None:
        """Get full server detail with tools."""
        if server_id.startswith("npm:"):
            return await self._client.get_server_detail(server_id[4:], source="npm")
        if server_id.startswith("pypi:"):
            return await self._client.get_server_detail(server_id[5:], source="pypi")

        servers = await self._ensure_populated()
        server_from_cache = None
        sid = server_id.lower()
        for s in servers:
            if (s.get("id", "").lower() == sid
                or s.get("name", "").lower() == sid
                or s.get("display_name", "").lower() == sid):
                server_from_cache = s
                break

        if server_from_cache:
            source = server_from_cache.get("source_registry", "")
            name = server_from_cache.get("name", server_id)
            if source in ("smithery", "npm", "pypi"):
                detail = await self._client.get_server_detail(name, source=source)
                if detail:
                    return detail
            return server_from_cache

        detail = await self._client.get_server_detail(server_id, source="smithery")
        if detail:
            return detail

        for s in servers:
            if server_id.lower() in s.get("name", "").lower() or server_id.lower() in s.get("display_name", "").lower():
                return s
        return None

    async def get_categories(self) -> list[dict]:
        servers = await self._ensure_populated()
        if not servers:
            return []
        cat_counts: dict[str, int] = {}
        keywords = ["database", "files", "search", "ai", "developer", "web", "api", "cloud", "data", "communication", "security", "monitoring"]
        for s in servers:
            desc = (s.get("description", "") + " " + s.get("name", "")).lower()
            for kw in keywords:
                if kw in desc:
                    cat_counts[kw] = cat_counts.get(kw, 0) + 1
        return [{"name": k, "count": v} for k, v in sorted(cat_counts.items(), key=lambda x: -x[1])]
