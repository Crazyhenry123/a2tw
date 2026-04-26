"""Persistent memory system for the Expert Agent.

Stores per-workspace and global (cross-workspace) memories for each user.
Uses LLM to extract memories from conversations, with relevance scoring
and automatic eviction of stale entries.
"""

import json
import logging
import math
from datetime import datetime, timezone, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.bedrock_client import create_model

logger = logging.getLogger(__name__)

# Default storage limits (bytes) — can be overridden by admin at department level
DEFAULT_GLOBAL_STORAGE_LIMIT = 100 * 1024 * 1024   # 100 MB
DEFAULT_WORKSPACE_STORAGE_LIMIT = 10 * 1024 * 1024  # 10 MB per workspace

# Retrieval budgets (tokens) — for prompt injection
WORKSPACE_RETRIEVAL_BUDGET = 2_000
GLOBAL_RETRIEVAL_BUDGET = 1_000

# TTL defaults by category (days)
CATEGORY_TTL = {
    "session_summary": 90,
    "design_decision": 180,
    "preference": 365,
    "fact": 365,
    "pattern": 180,
    "resource_note": 30,
    "iteration_note": 90,
}

EXTRACTION_PROMPT = """\
Analyze the following conversation and extract memories worth saving for future sessions.
For each memory, output a JSON object on a separate line:

{"category": "...", "content": "...", "importance": 0.0-1.0}

Categories:
- session_summary: Brief summary of what was discussed/designed
- design_decision: Specific architecture or design choice the user made
- preference: User preference about tools, models, patterns, or workflows
- fact: Factual information about the user's environment or requirements
- pattern: Recurring pattern in how the user builds systems
- resource_note: Information about specific AWS resources or data sources
- iteration_note: Changes made during system iteration

Rules:
- Only extract genuinely useful information that would help in future sessions
- Do NOT extract trivial greetings, confirmations, or generic exchanges
- Each memory should be a concise, standalone statement (1-2 sentences max)
- importance: 1.0 = critical to remember, 0.5 = moderately useful, 0.1 = minor detail
- Output ONLY the JSON lines, nothing else. If nothing worth remembering, output nothing.

Conversation:
{conversation}
"""


def _estimate_tokens(text: str) -> int:
    """Rough token estimate: ~4 chars per token."""
    return max(1, len(text) // 4)


def _format_bytes(b: int) -> str:
    """Human-readable byte size."""
    if b < 1024:
        return f"{b} B"
    elif b < 1024 * 1024:
        return f"{b / 1024:.1f} KB"
    else:
        return f"{b / (1024 * 1024):.1f} MB"


class MemoryManager:
    def __init__(self, session: AsyncSession, redis_client=None):
        self.session = session
        self.redis = redis_client

    # ------------------------------------------------------------------
    # Retrieve
    # ------------------------------------------------------------------

    async def get_relevant_memories(
        self, user_id: str, workspace_id: str | None = None, token_budget: int = 3000,
    ) -> str:
        """Retrieve and format relevant memories for prompt injection."""
        parts = []
        total_tokens = 0

        # Workspace memories
        if workspace_id:
            ws_memories = await self._fetch_memories(user_id, workspace_id, WORKSPACE_RETRIEVAL_BUDGET)
            if ws_memories:
                parts.append("### Workspace Memories")
                for m in ws_memories:
                    line = f"- [{m['category']}] {m['content']}"
                    t = _estimate_tokens(line)
                    if total_tokens + t > token_budget:
                        break
                    parts.append(line)
                    total_tokens += t

        # Global memories
        global_memories = await self._fetch_memories(user_id, None, GLOBAL_RETRIEVAL_BUDGET)
        if global_memories:
            parts.append("\n### Global Memories")
            for m in global_memories:
                line = f"- [{m['category']}] {m['content']}"
                t = _estimate_tokens(line)
                if total_tokens + t > token_budget:
                    break
                parts.append(line)
                total_tokens += t

        if not parts:
            return ""

        header = "## Your Memories About This User\n\n"
        footer = "\n\nUse these memories to provide continuity. Reference past decisions when relevant."
        return header + "\n".join(parts) + footer

    async def _fetch_memories(self, user_id: str, workspace_id: str | None, token_limit: int) -> list[dict]:
        """Fetch memories sorted by relevance, within token budget."""
        if workspace_id:
            result = await self.session.execute(text(
                "SELECT id, category, content, relevance_score, token_count, created_at, last_accessed_at"
                " FROM generator.agent_memories"
                " WHERE user_id = :uid AND workspace_id = :wid AND (expires_at IS NULL OR expires_at > NOW())"
                " ORDER BY relevance_score DESC LIMIT 20"
            ), {"uid": user_id, "wid": workspace_id})
        else:
            result = await self.session.execute(text(
                "SELECT id, category, content, relevance_score, token_count, created_at, last_accessed_at"
                " FROM generator.agent_memories"
                " WHERE user_id = :uid AND workspace_id IS NULL AND (expires_at IS NULL OR expires_at > NOW())"
                " ORDER BY relevance_score DESC LIMIT 20"
            ), {"uid": user_id})

        rows = result.mappings().all()
        memories = []
        total = 0
        ids = []
        for r in rows:
            tc = r["token_count"] or _estimate_tokens(r["content"])
            if total + tc > token_limit:
                break
            memories.append({
                "id": str(r["id"]),
                "category": r["category"],
                "content": r["content"],
                "relevance_score": r["relevance_score"],
                "token_count": tc,
                "created_at": r["created_at"],
                "last_accessed_at": r["last_accessed_at"],
            })
            ids.append(str(r["id"]))
            total += tc

        # Update last_accessed_at
        if ids:
            await self.session.execute(text(
                "UPDATE generator.agent_memories SET last_accessed_at = NOW() WHERE id = ANY(CAST(:ids AS uuid[]))"
            ), {"ids": ids})

        return memories

    # ------------------------------------------------------------------
    # Store (via LLM extraction)
    # ------------------------------------------------------------------

    async def extract_and_store(
        self, user_id: str, workspace_id: str, messages: list[dict],
        session_id: str, model_id: str,
    ) -> list[dict]:
        """Use LLM to extract memories from conversation, then store them."""
        if len(messages) < 2:
            return []

        # Format conversation for extraction
        conv_text = "\n".join(f"[{m['role']}] {m['content'][:500]}" for m in messages[-10:])
        prompt = EXTRACTION_PROMPT.replace("{conversation}", conv_text)

        try:
            # Use Haiku for cost-efficient extraction
            model = create_model("us.anthropic.claude-haiku-4-5-20251001")
            from strands import Agent
            extractor = Agent(model=model, system_prompt="You extract structured memories from conversations.", callback_handler=None)
            result = str(extractor(prompt))

            stored = []
            for line in result.strip().split("\n"):
                line = line.strip()
                if not line or not line.startswith("{"):
                    continue
                try:
                    mem = json.loads(line)
                    if not all(k in mem for k in ("category", "content")):
                        continue

                    category = mem["category"]
                    if category not in CATEGORY_TTL:
                        continue

                    content = mem["content"][:500]
                    importance = min(1.0, max(0.1, float(mem.get("importance", 0.7))))
                    token_count = _estimate_tokens(content)
                    ttl_days = CATEGORY_TTL[category]
                    expires_at = datetime.now(timezone.utc) + timedelta(days=ttl_days)

                    # Check for duplicates (simple substring match)
                    dup = await self.session.execute(text(
                        "SELECT id FROM generator.agent_memories"
                        " WHERE user_id = :uid AND content ILIKE :pattern LIMIT 1"
                    ), {"uid": user_id, "pattern": f"%{content[:80]}%"})
                    if dup.first():
                        # Update existing instead of creating duplicate
                        await self.session.execute(text(
                            "UPDATE generator.agent_memories SET relevance_score = GREATEST(relevance_score, :score),"
                            " last_accessed_at = NOW() WHERE user_id = :uid AND content ILIKE :pattern"
                        ), {"uid": user_id, "score": importance, "pattern": f"%{content[:80]}%"})
                        continue

                    # Store workspace-scoped memory
                    await self.session.execute(text(
                        "INSERT INTO generator.agent_memories"
                        " (user_id, workspace_id, category, content, relevance_score, token_count, source_session_id, expires_at)"
                        " VALUES (:uid, :wid, :cat, :content, :score, :tokens, :sid, :expires)"
                    ), {
                        "uid": user_id, "wid": workspace_id, "cat": category,
                        "content": content, "score": importance, "tokens": token_count,
                        "sid": session_id, "expires": expires_at,
                    })

                    # Also store preferences and patterns as global memory
                    if category in ("preference", "pattern", "fact"):
                        await self.session.execute(text(
                            "INSERT INTO generator.agent_memories"
                            " (user_id, workspace_id, category, content, relevance_score, token_count, source_session_id, expires_at)"
                            " VALUES (:uid, NULL, :cat, :content, :score, :tokens, :sid, :expires)"
                        ), {
                            "uid": user_id, "cat": category,
                            "content": content, "score": importance, "tokens": token_count,
                            "sid": session_id, "expires": expires_at,
                        })

                    stored.append({"category": category, "content": content, "importance": importance})

                except (json.JSONDecodeError, ValueError):
                    continue

            await self.session.commit()
            logger.info("Extracted %d memories for user %s in workspace %s", len(stored), user_id, workspace_id)
            return stored

        except Exception as e:
            logger.warning("Memory extraction failed: %s", e)
            return []

    # ------------------------------------------------------------------
    # Eviction
    # ------------------------------------------------------------------

    async def evict_stale(self, user_id: str) -> int:
        """Run relevance decay, TTL expiry, and budget enforcement."""
        count = 0

        # 1. Decay relevance for memories not accessed in 7 days
        result = await self.session.execute(text(
            "UPDATE generator.agent_memories"
            " SET relevance_score = relevance_score * 0.95"
            " WHERE user_id = :uid AND last_accessed_at < NOW() - INTERVAL '7 days'"
            " AND relevance_score > 0.1"
        ), {"uid": user_id})
        count += result.rowcount

        # 2. Delete expired
        result = await self.session.execute(text(
            "DELETE FROM generator.agent_memories WHERE user_id = :uid AND expires_at < NOW()"
        ), {"uid": user_id})
        count += result.rowcount

        # 3. Delete very low relevance
        result = await self.session.execute(text(
            "DELETE FROM generator.agent_memories WHERE user_id = :uid AND relevance_score < 0.05"
        ), {"uid": user_id})
        count += result.rowcount

        # 4. Enforce size-based workspace budgets
        ws_limit = await self._get_storage_limit(user_id, "placeholder")
        ws_result = await self.session.execute(text(
            "SELECT workspace_id, SUM(LENGTH(content)) as total_bytes"
            " FROM generator.agent_memories WHERE user_id = :uid AND workspace_id IS NOT NULL"
            " GROUP BY workspace_id HAVING SUM(LENGTH(content)) > :budget"
        ), {"uid": user_id, "budget": ws_limit})
        for row in ws_result.mappings():
            excess = row["total_bytes"] - ws_limit
            to_delete = await self.session.execute(text(
                "SELECT id, LENGTH(content) as size_bytes FROM generator.agent_memories"
                " WHERE user_id = :uid AND workspace_id = :wid"
                " ORDER BY relevance_score ASC LIMIT 50"
            ), {"uid": user_id, "wid": str(row["workspace_id"])})
            removed = 0
            for mem in to_delete.mappings():
                if removed >= excess:
                    break
                await self.session.execute(text(
                    "DELETE FROM generator.agent_memories WHERE id = :id"
                ), {"id": str(mem["id"])})
                removed += mem["size_bytes"]
                count += 1

        # 5. Enforce size-based global budget
        global_limit = await self._get_storage_limit(user_id, None)
        global_result = await self.session.execute(text(
            "SELECT SUM(LENGTH(content)) as total_bytes"
            " FROM generator.agent_memories WHERE user_id = :uid AND workspace_id IS NULL"
        ), {"uid": user_id})
        global_row = global_result.mappings().first()
        if global_row and (global_row["total_bytes"] or 0) > global_limit:
            excess = global_row["total_bytes"] - global_limit
            to_delete = await self.session.execute(text(
                "SELECT id, LENGTH(content) as size_bytes FROM generator.agent_memories"
                " WHERE user_id = :uid AND workspace_id IS NULL"
                " ORDER BY relevance_score ASC LIMIT 50"
            ), {"uid": user_id})
            removed = 0
            for mem in to_delete.mappings():
                if removed >= excess:
                    break
                await self.session.execute(text(
                    "DELETE FROM generator.agent_memories WHERE id = :id"
                ), {"id": str(mem["id"])})
                removed += mem["size_bytes"]
                count += 1

        await self.session.commit()
        return count

    # ------------------------------------------------------------------
    # CRUD (for API endpoints)
    # ------------------------------------------------------------------

    async def list_memories(
        self, user_id: str, workspace_id: str | None = None,
        category: str | None = None, limit: int = 50,
    ) -> list[dict]:
        """List memories for API response."""
        conditions = ["user_id = :uid"]
        params: dict = {"uid": user_id, "lim": limit}

        if workspace_id:
            conditions.append("workspace_id = :wid")
            params["wid"] = workspace_id
        else:
            conditions.append("workspace_id IS NULL")

        if category:
            conditions.append("category = :cat")
            params["cat"] = category

        where = " AND ".join(conditions)
        result = await self.session.execute(text(
            f"SELECT id, user_id, workspace_id, category, content, relevance_score,"
            f" token_count, source_session_id, created_at, last_accessed_at, expires_at"
            f" FROM generator.agent_memories WHERE {where}"
            f" ORDER BY relevance_score DESC LIMIT :lim"
        ), params)

        return [
            {
                "id": str(r["id"]),
                "user_id": str(r["user_id"]),
                "workspace_id": str(r["workspace_id"]) if r["workspace_id"] else None,
                "category": r["category"],
                "content": r["content"],
                "relevance_score": r["relevance_score"],
                "token_count": r["token_count"],
                "created_at": r["created_at"].isoformat() if r["created_at"] else None,
                "last_accessed_at": r["last_accessed_at"].isoformat() if r["last_accessed_at"] else None,
                "expires_at": r["expires_at"].isoformat() if r["expires_at"] else None,
            }
            for r in result.mappings()
        ]

    async def _get_storage_limit(self, user_id: str, workspace_id: str | None) -> int:
        """Get the storage limit in bytes, checking department-level overrides first."""
        default = DEFAULT_WORKSPACE_STORAGE_LIMIT if workspace_id else DEFAULT_GLOBAL_STORAGE_LIMIT
        try:
            # Check for department-level quota override
            result = await self.session.execute(text(
                "SELECT mq.global_memory_limit_bytes, mq.workspace_memory_limit_bytes"
                " FROM generator.memory_quotas mq"
                " JOIN identity.users u ON u.department = mq.department"
                " WHERE u.id = :uid"
            ), {"uid": user_id})
            row = result.mappings().first()
            if row:
                if workspace_id:
                    return row["workspace_memory_limit_bytes"] or default
                else:
                    return row["global_memory_limit_bytes"] or default
        except Exception:
            pass  # Table may not exist yet — use defaults
        return default

    async def get_usage(self, user_id: str, workspace_id: str | None = None) -> dict:
        """Get storage usage summary with size-based limits."""
        if workspace_id:
            result = await self.session.execute(text(
                "SELECT COALESCE(SUM(LENGTH(content)), 0) as used_bytes,"
                " COALESCE(SUM(token_count), 0) as total_tokens, COUNT(*) as count"
                " FROM generator.agent_memories WHERE user_id = :uid AND workspace_id = :wid"
            ), {"uid": user_id, "wid": workspace_id})
        else:
            result = await self.session.execute(text(
                "SELECT COALESCE(SUM(LENGTH(content)), 0) as used_bytes,"
                " COALESCE(SUM(token_count), 0) as total_tokens, COUNT(*) as count"
                " FROM generator.agent_memories WHERE user_id = :uid AND workspace_id IS NULL"
            ), {"uid": user_id})

        row = result.mappings().first()
        limit_bytes = await self._get_storage_limit(user_id, workspace_id)

        used = row["used_bytes"] if row else 0
        return {
            "used_bytes": used,
            "limit_bytes": limit_bytes,
            "used_tokens": row["total_tokens"] if row else 0,
            "memory_count": row["count"] if row else 0,
            "used_display": _format_bytes(used),
            "limit_display": _format_bytes(limit_bytes),
            "usage_percent": round((used / limit_bytes) * 100, 1) if limit_bytes > 0 else 0,
        }

    async def delete_memory(self, user_id: str, memory_id: str) -> bool:
        """Delete a single memory."""
        result = await self.session.execute(text(
            "DELETE FROM generator.agent_memories WHERE id = :id AND user_id = :uid"
        ), {"id": memory_id, "uid": user_id})
        await self.session.commit()
        return result.rowcount > 0

    async def clear_memories(self, user_id: str, workspace_id: str | None = None) -> int:
        """Clear all memories for a scope."""
        if workspace_id:
            result = await self.session.execute(text(
                "DELETE FROM generator.agent_memories WHERE user_id = :uid AND workspace_id = :wid"
            ), {"uid": user_id, "wid": workspace_id})
        else:
            result = await self.session.execute(text(
                "DELETE FROM generator.agent_memories WHERE user_id = :uid AND workspace_id IS NULL"
            ), {"uid": user_id})
        await self.session.commit()
        return result.rowcount
