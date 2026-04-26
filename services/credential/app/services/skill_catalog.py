"""Agent Skill catalog — pulls skills from multiple sources.

Sources:
  1. Anthropic official skills repo (github.com/anthropics/skills)
  2. Curated community SKILL.md repos (ok-skills, awesome-agent-skills, etc.)
  3. GitHub search for SKILL.md repos (topic-based discovery)

Skills are SKILL.md files with YAML frontmatter (name, description) plus optional
bundled scripts, templates, and reference docs.

Cache layout (single Redis key, JSON):
    {
        "items": [skill, ...],
        "last_synced_at": ISO8601,
        "per_source": {"anthropic": {...}, "github_community": {...}, "github_search": {...}},
        "version": 2,
    }

Each skill carries a `dir_sha` (when known) so incremental syncs can skip
re-fetching SKILL.md from dirs whose GitHub tree sha hasn't changed.
"""

import asyncio
import json
import logging
import os
import re
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, AsyncIterator

import httpx
from fastapi import HTTPException

from a2tw_common.clients.catalog_tiers import (
    DEFAULT_SKILL_CAPS,
    load_caps_from_env,
    split_by_tier,
)

from app.services.catalog_pins import load_pins

logger = logging.getLogger(__name__)

GITHUB_API = "https://api.github.com"
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
SKILLS_REPO = "anthropics/skills"
SKILLS_PATH = "skills"
RAW_BASE = "https://raw.githubusercontent.com/anthropics/skills/main/skills"
# Curated community skill repos (repos with multiple SKILL.md skills)
COMMUNITY_SKILL_REPOS = [
    "mxyhi/ok-skills",
    "heilcheng/awesome-agent-skills",
    "wondelai/skills",
]
# Fourth source — hand-curated skill pack pulled in as its own source_group
# so it can run unbounded instead of being subject to github_search caps.
EVERYTHING_CLAUDE_CODE_REPO = "pcoulbourne/everything-claude-code"
CACHE_KEY = "a2tw:skills:agent-catalog"
LOCK_KEY = "a2tw:skills:agent-catalog:lock"
LOCK_TTL = 300  # seconds; skill sync is slow (many GitHub calls), leave headroom
CACHE_TTL = 7 * 24 * 3600  # 7d safety net; sync is explicit
CACHE_VERSION = 3

ON_DEMAND_KEY = "a2tw:skills:agent-catalog:on_demand"
ON_DEMAND_TTL_KEY_PREFIX = "a2tw:skills:on_demand_ttl:"
ON_DEMAND_ITEM_TTL = 86400
PROMOTION_ZSET = "a2tw:skills:promotion_counts"
PROMOTION_THRESHOLD = 3

REQUEST_TIMEOUT = 15.0

ALL_SKILL_SOURCES = (
    "anthropic",
    "github_community",
    "everything_claude_code",
    "github_search",
)
GITHUB_RAW_TIMEOUT = 5.0
MAX_SKILL_DIRS_PER_REPO = 30
MAX_SKILL_DIRS_ECC = 200  # everything-claude-code pack is larger


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _github_headers() -> dict[str, str]:
    """Return GitHub API headers, with auth token if available."""
    headers: dict[str, str] = {"Accept": "application/vnd.github.v3+json"}
    if GITHUB_TOKEN:
        headers["Authorization"] = f"token {GITHUB_TOKEN}"
    return headers


def _parse_skill_md(content: str) -> dict[str, Any]:
    """Parse a SKILL.md file to extract YAML frontmatter and body."""
    frontmatter = {}
    body = content
    match = re.match(r'^---\s*\n(.*?)\n---\s*\n(.*)', content, re.DOTALL)
    if match:
        yaml_str = match.group(1)
        body = match.group(2)
        for line in yaml_str.split('\n'):
            if ':' in line:
                key, _, val = line.partition(':')
                frontmatter[key.strip()] = val.strip()
    return {"frontmatter": frontmatter, "body": body}


def _categorize_skill(name: str, desc: str) -> str:
    text = (name + " " + desc).lower()
    if any(w in text for w in ["doc", "word", "pdf", "pptx", "xlsx", "excel", "powerpoint", "spreadsheet"]):
        return "document"
    if any(w in text for w in ["design", "canvas", "art", "theme", "frontend", "web", "ui"]):
        return "creative"
    if any(w in text for w in ["api", "mcp", "build", "code", "test", "developer", "debug", "lint"]):
        return "development"
    if any(w in text for w in ["slack", "comms", "communication", "internal", "gif", "email", "chat"]):
        return "communication"
    if any(w in text for w in ["brand", "guideline"]):
        return "brand"
    if any(w in text for w in ["database", "sql", "postgres", "mongo", "redis"]):
        return "data"
    if any(w in text for w in ["deploy", "ci", "cd", "docker", "kubernetes", "aws", "cloud"]):
        return "devops"
    if any(w in text for w in ["search", "scrape", "crawl", "browse"]):
        return "search"
    if any(w in text for w in ["auth", "security", "encrypt", "credential"]):
        return "security"
    if any(w in text for w in ["github", "git", "jira", "linear", "project"]):
        return "project_management"
    if any(w in text for w in ["crm", "sales", "hubspot", "salesforce"]):
        return "sales"
    if any(w in text for w in ["finance", "payment", "stripe", "billing"]):
        return "finance"
    return "general"


def _skill_fingerprint(skill: dict) -> str:
    keys = ("name", "display_name", "description", "source", "category", "repository_url", "skill_format", "stars")
    return "|".join(str(skill.get(k, "")) for k in keys)


class SkillCatalogService:
    def __init__(self, redis):
        self.redis = redis

    async def _load_cache(self) -> dict:
        raw = await self.redis.get(CACHE_KEY)
        if not raw:
            return {"items": [], "last_synced_at": None, "per_source": {}, "version": CACHE_VERSION}
        try:
            data = json.loads(raw)
        except Exception:
            return {"items": [], "last_synced_at": None, "per_source": {}, "version": CACHE_VERSION}
        if isinstance(data, list):
            data = {"items": data, "last_synced_at": None, "per_source": {}}
        data.setdefault("items", [])
        data.setdefault("per_source", {})
        data.setdefault("last_synced_at", None)
        prior_version = int(data.get("version") or 0)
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

    async def _source_for(self, source: str, prev_items: list[dict]) -> list[dict]:
        """Fetch a single sub-source, reusing prior cached content where possible."""
        if source == "anthropic":
            return await self._fetch_anthropic_skills(prev_items)
        if source == "github_community":
            return await self._fetch_curated_community_skills(prev_items)
        if source == "everything_claude_code":
            return await self._fetch_everything_claude_code(prev_items)
        if source == "github_search":
            return await self._fetch_github_search_skills(prev_items)
        return []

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
                logger.warning("Failed to release skill sync lock", exc_info=True)

    async def sync(self, source: str | None = None) -> dict:
        """Incremental sync across one or all sources.

        Serialized via Redis lock to prevent racing writes.
        """
        async with self._sync_lock():
            return await self._sync_unlocked(source=source)

    async def _sync_unlocked(self, source: str | None) -> dict:
        started = time.monotonic()
        cache = await self._load_cache()
        sources = [source] if source else list(ALL_SKILL_SOURCES)

        # Group existing items by source for reuse hints
        existing_by_source: dict[str, list[dict]] = {s: [] for s in sources}
        for item in cache["items"]:
            src = _source_group(item.get("source", ""))
            if src in existing_by_source:
                existing_by_source[src].append(item)

        results = await asyncio.gather(
            *[self._source_for(s, existing_by_source[s]) for s in sources],
            return_exceptions=True,
        )
        fetched_per_source: dict[str, list[dict]] = {}
        failed_sources: set[str] = set()
        for s, res in zip(sources, results):
            prev_count = len(existing_by_source[s])
            if isinstance(res, Exception):
                logger.warning("Skill source %s failed: %s", s, res)
                fetched_per_source[s] = []
                if prev_count > 0:
                    failed_sources.add(s)
            else:
                fetched_per_source[s] = res
                # Empty upstream response when we had data before = treat as transient failure.
                # Note: _fetch_* methods already return list(prev_items) on hard failure. An
                # empty-but-successful response (rate limit, transient 200-with-no-items) is
                # what this guards against.
                if not res and prev_count > 0:
                    logger.warning(
                        "Skill source %s returned 0 items but cache had %d; preserving cached items",
                        s, prev_count,
                    )
                    failed_sources.add(s)

        # Build existing index (by id) for diff detection
        existing_by_id: dict[str, dict] = {item["id"]: item for item in cache["items"] if item.get("id")}

        # Dedupe fresh items across this sync, skipping failed sources
        fresh_unique: list[dict] = []
        fresh_ids: set[str] = set()
        for s in sources:
            if s in failed_sources:
                continue
            for item in fetched_per_source[s]:
                iid = item.get("id")
                if not iid or iid in fresh_ids:
                    continue
                fresh_ids.add(iid)
                fresh_unique.append(item)

        # Carry items whose source group was NOT synced this round, plus items
        # from source groups that failed (preserve their prior cache).
        synced_sources = set(sources)
        replaced_sources = synced_sources - failed_sources
        merged_by_id: dict[str, dict] = {
            item["id"]: item
            for item in cache["items"]
            if item.get("id") and _source_group(item.get("source", "")) not in replaced_sources
        }

        added = 0
        updated = 0
        for item in fresh_unique:
            iid = item["id"]
            prev = existing_by_id.get(iid)
            if prev is None:
                added += 1
            elif _skill_fingerprint(prev) != _skill_fingerprint(item):
                updated += 1
            merged_by_id[iid] = item

        old_ids_in_replaced = {
            item["id"] for item in cache["items"]
            if item.get("id") and _source_group(item.get("source", "")) in replaced_sources
        }
        removed = len(old_ids_in_replaced - fresh_ids)

        merged_items = list(merged_by_id.values())

        # Stamp each item with its normalized source group so split_by_tier
        # can cap consistently regardless of the raw `source` value
        # (e.g. "github:mxyhi/ok-skills" → "github_community").
        for item in merged_items:
            item["source_registry"] = _source_group(item.get("source", ""))

        promotion_ids = await self._consume_promotions()
        if promotion_ids:
            for item in merged_items:
                if item.get("id") in promotion_ids:
                    item["promotion_force_tier1"] = True

        pins, exclusions = load_pins("skills")
        caps = load_caps_from_env(DEFAULT_SKILL_CAPS)
        tier1_items, tier2_items = split_by_tier(
            merged_items, pins=pins, exclusions=exclusions, caps=caps
        )
        for it in tier1_items + tier2_items:
            it.pop("promotion_force_tier1", None)

        per_source_meta = dict(cache.get("per_source", {}))
        now = _now_iso()
        for s in sources:
            src_items = [
                i for i in tier1_items if _source_group(i.get("source", "")) == s
            ]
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
            "Skills sync: sources=%s added=%d updated=%d removed=%d tier1=%d tier2=%d elapsed=%dms",
            sources, added, updated, removed, len(tier1_items), len(tier2_items), elapsed_ms,
        )
        return {
            "synced": len(fresh_unique),
            "total": len(tier1_items),
            "tier1_count": len(tier1_items),
            "tier2_count": len(tier2_items),
            "promoted_this_sync": sorted(promotion_ids),
            "added": added,
            "updated": updated,
            "removed": removed,
            "sources": sources,
            "breakdown": breakdown,
            "last_synced_at": now,
            "elapsed_ms": elapsed_ms,
        }

    async def _consume_promotions(self) -> set[str]:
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
            logger.warning("Skill promotion ZSET read failed", exc_info=True)
            return set()

    async def record_selection(self, item_id: str) -> None:
        if not item_id:
            return
        try:
            new_score = await self.redis.zincrby(PROMOTION_ZSET, 1, item_id)
            cap = PROMOTION_THRESHOLD * 2
            if new_score is not None and float(new_score) > cap:
                await self.redis.zadd(PROMOTION_ZSET, {item_id: cap})
        except Exception:
            logger.warning("record_selection failed for %s", item_id, exc_info=True)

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
            logger.warning("Skill on-demand write failed", exc_info=True)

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

    async def _reap_expired_on_demand(self) -> None:
        """Pipelined sentinel check so search() stays O(1) round-trips."""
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
            logger.warning("Skill on-demand reap failed", exc_info=True)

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
            "all_sources": list(ALL_SKILL_SOURCES),
        }

    async def _ensure_populated(self, max_wait: float = 60.0) -> list[dict]:
        """Return cached skills; trigger a sync if cache is cold.

        If another sync is already in progress (409), poll until it lands or
        the lock expires — otherwise concurrent first-load requests all see an
        empty catalog while the winning sync is still running.
        """
        skills = await self._items()
        if skills:
            return skills
        try:
            await self.sync()
        except HTTPException as e:
            if e.status_code != 409:
                raise
            deadline = time.monotonic() + max_wait
            while time.monotonic() < deadline:
                await asyncio.sleep(1.0)
                skills = await self._items()
                if skills:
                    return skills
                lock_still_held = await self.redis.get(LOCK_KEY)
                if not lock_still_held:
                    return await self._items()
        except Exception:
            logger.warning("Cold-cache auto-sync failed", exc_info=True)
        return await self._items()

    @staticmethod
    def _filter_skills(
        skills: list[dict],
        query: str,
        category: str | None,
        source: str | None,
    ) -> list[dict]:
        out = skills
        if query:
            q = query.lower()
            out = [
                s for s in out
                if q in s["name"].lower()
                or q in s["description"].lower()
                or q in s.get("display_name", "").lower()
            ]
        if category:
            out = [s for s in out if s.get("category", "").lower() == category.lower()]
        if source:
            src = source.lower()
            out = [
                s for s in out
                if s.get("source", "").lower() == src
                or s.get("source", "").lower().startswith(f"{src}:")
            ]
        return out

    async def search(self, query: str = "", category: str | None = None, source: str | None = None, limit: int = 50) -> list[dict]:
        skills = await self._ensure_populated()
        if not skills and not query:
            return []
        await self._reap_expired_on_demand()
        results = self._filter_skills(skills, query, category, source)
        if query and len(results) < 5:
            on_demand = await self._read_on_demand_items()
            existing_ids = {r.get("id") for r in results}
            extra = [
                i for i in self._filter_skills(on_demand, query, category, source)
                if i.get("id") not in existing_ids
            ]
            results.extend(extra)
        return results[:limit]

    async def stream_search(self, query: str) -> AsyncIterator[dict[str, Any]]:
        """Live skill-catalog search streamed over SSE.

        Mirrors MCPCatalogService.stream_search: cached hits first, then one
        event per source as it returns, heartbeats, then done. Writes new
        results into the on-demand hash for the next plain search() call.
        """
        from app.services.mcp_catalog import (
            SSE_HEARTBEAT_SECONDS,
            SSE_MAX_SECONDS,
        )

        deadline = time.monotonic() + SSE_MAX_SECONDS
        cached = self._filter_skills(await self._items(), query, None, None)
        yield {"event": "cached", "data": {"count": len(cached), "items": cached[:25]}}

        seen_ids: set[str] = {c.get("id") for c in cached if c.get("id")}
        new_items: list[dict] = []

        async def fetch(source: str) -> tuple[str, list[dict]]:
            try:
                items = await self._source_for(source, prev_items=[])
                # Tag tier/pinned for consumer rendering.
                for i in items:
                    i["tier"] = 2
                    i["pinned"] = False
                    i["source_registry"] = _source_group(i.get("source", ""))
                # Filter by query client-side (sources return full repo contents).
                q = query.lower()
                return source, [
                    i for i in items
                    if not q
                    or q in i.get("name", "").lower()
                    or q in i.get("description", "").lower()
                ]
            except Exception:
                logger.warning("skill stream_search %s failed", source, exc_info=True)
                return source, []

        last_heartbeat = time.monotonic()
        tasks = [asyncio.create_task(fetch(s)) for s in ALL_SKILL_SOURCES]
        try:
            while tasks:
                remaining = max(0.1, deadline - time.monotonic())
                done, pending = await asyncio.wait(
                    tasks,
                    timeout=min(remaining, SSE_HEARTBEAT_SECONDS),
                    return_when=asyncio.FIRST_COMPLETED,
                )
                tasks = list(pending)

                if not done and time.monotonic() - last_heartbeat >= SSE_HEARTBEAT_SECONDS:
                    yield {"event": "heartbeat", "data": {}}
                    last_heartbeat = time.monotonic()

                for t in done:
                    src, items = await t
                    fresh = [i for i in items if i.get("id") not in seen_ids]
                    for i in fresh:
                        seen_ids.add(i.get("id"))
                    new_items.extend(fresh)
                    yield {
                        "event": "source",
                        "data": {"source": src, "count": len(fresh), "items": fresh},
                    }
                    last_heartbeat = time.monotonic()

                if time.monotonic() >= deadline:
                    break

            await self._write_on_demand(new_items)
        finally:
            for t in tasks:
                t.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
        yield {"event": "done", "data": {"total_new": len(new_items)}}

    async def get_skill(self, skill_id: str) -> dict | None:
        skills = await self._ensure_populated()
        if not skills:
            return None
        # Also match the on-demand hash so Tier 2 items surface in detail.
        on_demand = await self._read_on_demand_items()
        for s in skills + on_demand:
            if (
                s.get("id") == skill_id
                or s.get("name") == skill_id
                or s.get("display_name") == skill_id
            ):
                if s.get("source") == "anthropic/skills" and not s.get("skill_md_content"):
                    s["skill_md_content"] = await self._fetch_skill_md(s["name"])
                    s["files"] = await self._fetch_skill_files(s["name"])
                if s.get("source", "").startswith("github:") and not s.get("skill_md_content"):
                    s["skill_md_content"] = await self._fetch_community_skill_md(s)
                return s
        return None

    async def get_categories(self) -> list[dict]:
        skills = await self._items()
        cats: dict[str, int] = {}
        for s in skills:
            cat = s.get("category", "general")
            cats[cat] = cats.get(cat, 0) + 1
        return [{"name": k, "count": v} for k, v in sorted(cats.items(), key=lambda x: -x[1])]

    # ── Source 1: Anthropic Official Skills ────────────────────────

    async def _fetch_anthropic_skills(self, prev_items: list[dict]) -> list[dict]:
        """Fetch Anthropic skills. Reuses cached content when dir sha matches."""
        prev_by_name: dict[str, dict] = {p["name"]: p for p in prev_items if p.get("name")}
        skills: list[dict] = []
        try:
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT, headers=_github_headers()) as client:
                resp = await client.get(f"{GITHUB_API}/repos/{SKILLS_REPO}/contents/{SKILLS_PATH}")
                if resp.status_code != 200:
                    return list(prev_items)  # preserve previous on API failure
                dirs = [item for item in resp.json() if item["type"] == "dir"]

                async def build(d: dict) -> dict | None:
                    name = d["name"]
                    dir_sha = d.get("sha")
                    prev = prev_by_name.get(name)
                    if prev and prev.get("dir_sha") == dir_sha and dir_sha:
                        # Unchanged — reuse cached record as-is
                        return prev

                    skill_md = await self._fetch_skill_md(name)
                    parsed = _parse_skill_md(skill_md) if skill_md else {"frontmatter": {}, "body": ""}
                    fm = parsed["frontmatter"]
                    description = fm.get("description", "")
                    display_name = fm.get("name", name.replace("-", " ").title())
                    body = parsed["body"].strip()
                    summary = ""
                    for line in body.split("\n"):
                        line = line.strip()
                        if line and not line.startswith("#") and not line.startswith("```") and not line.startswith("<"):
                            summary = line[:200]
                            break
                    category = _categorize_skill(name, description + " " + summary)
                    return {
                        "id": f"anthropic:{name}",
                        "name": name,
                        "display_name": display_name,
                        "description": description or summary or f"Agent skill: {name}",
                        "source": "anthropic/skills",
                        "category": category,
                        "repository_url": f"https://github.com/{SKILLS_REPO}/tree/main/{SKILLS_PATH}/{name}",
                        "skill_format": "SKILL.md",
                        "dir_sha": dir_sha,
                    }

                built = await asyncio.gather(*(build(d) for d in dirs), return_exceptions=True)
                for item in built:
                    if isinstance(item, dict):
                        skills.append(item)
        except Exception:
            logger.warning("Failed to fetch Anthropic skills from GitHub", exc_info=True)
            return list(prev_items)
        return skills

    async def _fetch_skill_md(self, skill_name: str) -> str:
        try:
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
                resp = await client.get(f"{RAW_BASE}/{skill_name}/SKILL.md")
                if resp.status_code == 200:
                    return resp.text
        except Exception:
            pass
        return ""

    async def _fetch_skill_files(self, skill_name: str) -> list[dict]:
        try:
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT, headers=_github_headers()) as client:
                resp = await client.get(f"{GITHUB_API}/repos/{SKILLS_REPO}/contents/{SKILLS_PATH}/{skill_name}")
                if resp.status_code == 200:
                    return [{"name": f["name"], "type": f["type"], "size": f.get("size", 0), "url": f.get("html_url", "")} for f in resp.json()]
        except Exception:
            pass
        return []

    # ── Source 2: Curated Community SKILL.md Repos ──────────────────

    async def _fetch_curated_community_skills(self, prev_items: list[dict]) -> list[dict]:
        all_skills: list[dict] = []
        try:
            async with httpx.AsyncClient(timeout=30.0, headers=_github_headers()) as client:
                results = await asyncio.gather(
                    *[self._fetch_repo_skill_dirs(client, r, prev_items) for r in COMMUNITY_SKILL_REPOS],
                    return_exceptions=True,
                )
                for res in results:
                    if isinstance(res, list):
                        all_skills.extend(res)
        except Exception:
            logger.warning("Failed to fetch curated community skills", exc_info=True)
            return list(prev_items)
        return all_skills

    # ── Source 3: everything-claude-code (hand-curated pack) ─────────

    async def _fetch_everything_claude_code(self, prev_items: list[dict]) -> list[dict]:
        """Pulls SKILL.md entries from pcoulbourne/everything-claude-code.

        Reuses `_fetch_repo_skill_dirs` which already handles dir_sha
        short-circuiting + main/master branch fallback.
        """
        try:
            async with httpx.AsyncClient(
                timeout=30.0, headers=_github_headers()
            ) as client:
                return await self._fetch_repo_skill_dirs(
                    client, EVERYTHING_CLAUDE_CODE_REPO, prev_items,
                    max_dirs=MAX_SKILL_DIRS_ECC,
                )
        except Exception:
            logger.warning(
                "everything-claude-code fetch failed", exc_info=True
            )
            return list(prev_items)

    async def _fetch_repo_skill_dirs(
        self,
        client: httpx.AsyncClient,
        full_name: str,
        prev_items: list[dict],
        max_dirs: int = MAX_SKILL_DIRS_PER_REPO,
    ) -> list[dict]:
        """Scan a repo for SKILL.md-containing directories, reusing by sha when possible."""
        prev_by_id: dict[str, dict] = {p["id"]: p for p in prev_items if p.get("id")}
        skills: list[dict] = []

        resp = await client.get(f"{GITHUB_API}/repos/{full_name}/contents")
        if resp.status_code != 200:
            return []
        root_items = resp.json()
        if not isinstance(root_items, list):
            return []
        dirs = [item for item in root_items if item["type"] == "dir"]

        skills_dir = next((d for d in dirs if d["name"] == "skills"), None)
        if skills_dir:
            resp2 = await client.get(f"{GITHUB_API}/repos/{full_name}/contents/skills")
            if resp2.status_code == 200:
                dirs = [item for item in resp2.json() if item["type"] == "dir"]
                path_prefix = "skills"
            else:
                return []
        else:
            path_prefix = ""

        async def build(d: dict) -> dict | None:
            name = d["name"]
            if name.startswith(".") or name in ("node_modules", "__pycache__", "spec", "template", ".github"):
                return None
            dir_sha = d.get("sha")
            iid = f"community:{full_name}/{name}"
            prev = prev_by_id.get(iid)
            if prev and prev.get("dir_sha") == dir_sha and dir_sha:
                return prev

            skill_path = f"{path_prefix}/{name}" if path_prefix else name
            for branch in ("main", "master"):
                raw_url = f"https://raw.githubusercontent.com/{full_name}/{branch}/{skill_path}/SKILL.md"
                try:
                    md_resp = await client.get(raw_url, timeout=GITHUB_RAW_TIMEOUT)
                except httpx.TimeoutException:
                    continue
                if md_resp.status_code == 200:
                    parsed = _parse_skill_md(md_resp.text)
                    fm = parsed["frontmatter"]
                    description = fm.get("description", "")
                    display_name = fm.get("name", name.replace("-", " ").title())
                    category = _categorize_skill(name, description)
                    return {
                        "id": iid,
                        "name": f"{full_name.split('/')[-1]}/{name}",
                        "display_name": display_name,
                        "description": description or f"Community skill: {name}",
                        "source": f"github:{full_name}",
                        "category": category,
                        "repository_url": f"https://github.com/{full_name}/tree/{branch}/{skill_path}",
                        "skill_format": "SKILL.md",
                        "dir_sha": dir_sha,
                    }
            return None

        built = await asyncio.gather(
            *(build(d) for d in dirs[:max_dirs]),
            return_exceptions=True,
        )
        for item in built:
            if isinstance(item, dict):
                skills.append(item)
        return skills

    async def _fetch_community_skill_md(self, skill: dict) -> str:
        repo_url = skill.get("repository_url", "")
        if not repo_url:
            return ""
        try:
            raw_url = repo_url.replace("github.com", "raw.githubusercontent.com").replace("/tree/", "/")
            raw_url = f"{raw_url}/SKILL.md"
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
                resp = await client.get(raw_url)
                if resp.status_code == 200:
                    return resp.text
        except Exception:
            pass
        return ""

    # ── Source 3: GitHub Search for SKILL.md Repos ────────────────

    async def _fetch_github_search_skills(self, prev_items: list[dict]) -> list[dict]:
        skills: list[dict] = []
        try:
            already_seen = {r.lower() for r in COMMUNITY_SKILL_REPOS}
            already_seen.add("anthropics/skills")

            async with httpx.AsyncClient(timeout=30.0, headers=_github_headers()) as client:
                resp = await client.get(
                    f"{GITHUB_API}/search/repositories",
                    params={
                        "q": "topic:agent-skills topic:skill-md",
                        "sort": "stars",
                        "order": "desc",
                        "per_page": 30,
                    },
                )
                if resp.status_code != 200:
                    logger.warning("GitHub search returned %d", resp.status_code)
                    return list(prev_items)
                data = resp.json()

                async def handle_repo(repo: dict) -> list[dict]:
                    full_name = repo["full_name"]
                    if full_name.lower() in already_seen:
                        return []
                    repo_name = repo["name"]
                    description = (repo.get("description") or "")[:300]
                    stars = repo.get("stargazers_count", 0)
                    sub_skills = await self._fetch_repo_skill_dirs(client, full_name, prev_items)
                    if sub_skills:
                        for s in sub_skills:
                            s["stars"] = stars
                        return sub_skills
                    category = _categorize_skill(repo_name, description)
                    return [{
                        "id": f"github:{full_name}",
                        "name": repo_name,
                        "display_name": repo_name.replace("-", " ").title(),
                        "description": description or f"Community agent skill: {repo_name}",
                        "source": f"github:{full_name}",
                        "category": category,
                        "repository_url": repo.get("html_url", ""),
                        "skill_format": "SKILL.md",
                        "stars": stars,
                    }]

                repo_items = data.get("items", [])
                seen_this_run: set[str] = set()
                # Dedupe before fan-out
                unique_repos = []
                for r in repo_items:
                    fn = r.get("full_name", "").lower()
                    if fn and fn not in already_seen and fn not in seen_this_run:
                        seen_this_run.add(fn)
                        unique_repos.append(r)
                results = await asyncio.gather(
                    *(handle_repo(r) for r in unique_repos),
                    return_exceptions=True,
                )
                for res in results:
                    if isinstance(res, list):
                        skills.extend(res)
        except Exception:
            logger.warning("Failed to fetch GitHub search skills", exc_info=True)
            return list(prev_items)
        return skills


def _source_group(source: str) -> str:
    """Map a skill's `source` field to its source group for cache partitioning."""
    if source == "anthropic/skills":
        return "anthropic"
    if source.startswith("github:"):
        tail = source.split(":", 1)[1].lower()
        if tail == EVERYTHING_CLAUDE_CODE_REPO.lower():
            return "everything_claude_code"
        if tail in {r.lower() for r in COMMUNITY_SKILL_REPOS}:
            return "github_community"
        return "github_search"
    return "github_search"
