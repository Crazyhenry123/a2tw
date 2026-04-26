"""Multi-level Memory Manager — persona, MOB design notes, and system memory.

Control-plane memory tiers (pre-deployment):
  - System (10%): cross-workspace patterns, user preferences (workspace_id IS NULL)
  - MOB design notes (20%): persistent knowledge about MOB purpose, constraints, learnings
  - Agent persona (70%): workspace-scoped design context, decisions, preferences

Runtime-only (post-deployment, not active in control plane):
  - MOB blackboard: ephemeral Redis shared state during execution (unused pre-deploy)
"""

import json
import logging
from datetime import datetime, timezone
from typing import Any

import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

DEFAULT_TOTAL_TOKEN_BUDGET = 4000
BUDGET_SPLIT = {
    "system": 0.10,
    "mob_design_notes": 0.20,
    "persona": 0.70,
}
BLACKBOARD_TTL_MULTIPLIER = 2  # TTL = 2x deadlock_timeout_ms


class MultiLevelMemoryManager:

    def __init__(self, session: AsyncSession, redis_client: aioredis.Redis | None = None):
        self._session = session
        self._redis = redis_client

    # ── Unified retrieval ──────────────────────────────────────────────

    async def get_all_relevant_memories(
        self,
        user_id: str,
        workspace_id: str,
        total_token_budget: int = DEFAULT_TOTAL_TOKEN_BUDGET,
    ) -> str:
        """Retrieve memories from all control-plane levels for prompt injection.

        Returns a formatted string ready to insert into the system prompt.
        Token budgets: 70% persona, 20% MOB design notes, 10% system.
        """
        sections = []

        # 1. System memories (cross-workspace patterns)
        system_budget = int(total_token_budget * BUDGET_SPLIT["system"])
        system_memories = await self._get_system_memories(user_id, system_budget)
        if system_memories:
            sections.append(f"## Cross-Workspace Knowledge\n{system_memories}")

        # 2. MOB design notes (from all MOBs assigned to this workspace)
        mob_budget = int(total_token_budget * BUDGET_SPLIT["mob_design_notes"])
        mob_notes = await self._get_workspace_mob_notes(workspace_id, mob_budget)
        if mob_notes:
            sections.append(f"## Team Design Notes\n{mob_notes}")

        # 3. Agent persona memories (workspace-scoped)
        persona_budget = int(total_token_budget * BUDGET_SPLIT["persona"])
        persona = await self._get_persona_memories(user_id, workspace_id, persona_budget)
        if persona:
            sections.append(f"## Your Memory\n{persona}")

        if not sections:
            return ""

        header = "## Memories\n\nUse these to provide continuity with past sessions.\n\n"
        return header + "\n\n".join(sections)

    async def _get_workspace_mob_notes(self, workspace_id: str, token_budget: int) -> str:
        """Get design notes from all MOBs assigned to this workspace."""
        # Find MOB IDs for this workspace
        mob_result = await self._session.execute(text(
            "SELECT mob_id FROM workspaces.workspace_mobs WHERE workspace_id = :wid"
        ), {"wid": workspace_id})
        mob_ids = [str(r["mob_id"]) for r in mob_result.mappings()]

        if not mob_ids:
            return ""

        # Fetch design notes across all workspace MOBs
        # Uses IN clause with parameterized query
        placeholders = ", ".join(f":mid{i}" for i in range(len(mob_ids)))
        params = {f"mid{i}": mid for i, mid in enumerate(mob_ids)}
        result = await self._session.execute(text(
            f"SELECT m.name as mob_name, am.content, am.relevance_score"
            f" FROM generator.agent_memories am"
            f" JOIN mobs.mobs m ON CAST(m.id AS text) = CAST(am.workspace_id AS text)"
            f" WHERE am.workspace_id IN ({placeholders})"
            f"   AND am.category = 'mob_knowledge'"
            f"   AND (am.expires_at IS NULL OR am.expires_at > NOW())"
            f" ORDER BY am.relevance_score DESC, am.last_accessed_at DESC"
        ), params)

        notes = []
        total_tokens = 0
        for row in result.mappings():
            line = f"- [{row['mob_name']}] {row['content']}"
            est_tokens = len(line) // 4
            if total_tokens + est_tokens > token_budget:
                break
            notes.append(line)
            total_tokens += est_tokens

        return "\n".join(notes)

    async def extract_and_store(
        self, user_id: str, workspace_id: str, messages: list[dict],
        session_id: str, model_id: str,
    ) -> list[dict]:
        """Delegate memory extraction to the existing MemoryManager.

        The MemoryManager handles LLM-based extraction with category detection,
        duplicate checking, and TTL management. We wrap it here so callers
        only need one memory interface.
        """
        from app.services.memory_manager import MemoryManager
        mgr = MemoryManager(self._session, self._redis)
        return await mgr.extract_and_store(user_id, workspace_id, messages, session_id, model_id)

    # ── System level (cross-workspace) ─────────────────────────────────

    async def _get_system_memories(self, user_id: str, token_budget: int) -> str:
        """Retrieve cross-workspace memories (workspace_id IS NULL)."""
        result = await self._session.execute(text(
            "SELECT content, category, relevance_score"
            " FROM generator.agent_memories"
            " WHERE user_id = :uid AND workspace_id IS NULL"
            "   AND (expires_at IS NULL OR expires_at > NOW())"
            " ORDER BY relevance_score DESC, last_accessed_at DESC"
        ), {"uid": user_id})

        memories = []
        total_tokens = 0
        for row in result.mappings():
            est_tokens = len(row["content"]) // 4  # rough estimate
            if total_tokens + est_tokens > token_budget:
                break
            memories.append(f"- [{row['category']}] {row['content']}")
            total_tokens += est_tokens

        return "\n".join(memories)

    async def get_system_memories(self, user_id: str, token_budget: int = 400) -> str:
        """Public accessor for system memories."""
        return await self._get_system_memories(user_id, token_budget)

    async def promote_to_system(self, memory_id: str) -> bool:
        """Promote a workspace-scoped memory to system level (set workspace_id = NULL)."""
        result = await self._session.execute(text(
            "UPDATE generator.agent_memories SET workspace_id = NULL WHERE id = :mid"
        ), {"mid": memory_id})
        await self._session.commit()
        return result.rowcount > 0

    # ── MOB blackboard (ephemeral, Redis) ──────────────────────────────

    async def _get_mob_blackboard(self, mob_id: str, token_budget: int) -> str:
        """Get all blackboard entries for a MOB from Redis."""
        if not self._redis:
            return ""

        pattern = f"mob:{mob_id}:blackboard:*"
        entries = []
        total_tokens = 0

        async for key in self._redis.scan_iter(match=pattern, count=100):
            value = await self._redis.get(key)
            if value:
                field_name = key.split(":")[-1] if isinstance(key, str) else key.decode().split(":")[-1]
                est_tokens = len(str(value)) // 4
                if total_tokens + est_tokens > token_budget:
                    break
                entries.append(f"- {field_name}: {value}")
                total_tokens += est_tokens

        return "\n".join(entries)

    async def write_to_blackboard(
        self, mob_id: str, key: str, value: Any, ttl_ms: int | None = None,
    ) -> None:
        """Write a key-value pair to the MOB blackboard in Redis."""
        if not self._redis:
            logger.warning("Redis not available, blackboard write skipped")
            return

        redis_key = f"mob:{mob_id}:blackboard:{key}"
        serialized = json.dumps(value) if not isinstance(value, str) else value

        if ttl_ms:
            await self._redis.set(redis_key, serialized, px=ttl_ms)
        else:
            # Default TTL from MOB config
            ttl = await self._get_blackboard_ttl(mob_id)
            await self._redis.set(redis_key, serialized, px=ttl)

    async def read_from_blackboard(self, mob_id: str, key: str) -> Any | None:
        """Read a single blackboard entry."""
        if not self._redis:
            return None
        redis_key = f"mob:{mob_id}:blackboard:{key}"
        value = await self._redis.get(redis_key)
        if value:
            try:
                return json.loads(value)
            except (json.JSONDecodeError, TypeError):
                return value
        return None

    async def clear_blackboard(self, mob_id: str) -> int:
        """Clear all blackboard entries for a MOB. Returns count deleted."""
        if not self._redis:
            return 0
        pattern = f"mob:{mob_id}:blackboard:*"
        count = 0
        async for key in self._redis.scan_iter(match=pattern, count=100):
            await self._redis.delete(key)
            count += 1
        return count

    async def _get_blackboard_ttl(self, mob_id: str) -> int:
        """Get blackboard TTL from MOB harness deadlock_timeout_ms."""
        result = await self._session.execute(text(
            "SELECT deadlock_timeout_ms FROM mobs.mob_harnesses WHERE mob_id = :mid"
        ), {"mid": mob_id})
        row = result.mappings().first()
        deadlock_ms = row["deadlock_timeout_ms"] if row else 60000
        return deadlock_ms * BLACKBOARD_TTL_MULTIPLIER

    # ── MOB long-term memory ───────────────────────────────────────────

    async def _get_mob_longterm(self, mob_id: str, token_budget: int) -> str:
        """Get persistent MOB knowledge from agent_memories.

        Uses category='mob_knowledge' with workspace_id = mob_id convention.
        """
        # Check if long-term memory is enabled for this MOB
        config = await self._session.execute(text(
            "SELECT long_term_enabled FROM mobs.mob_memory_configs WHERE mob_id = :mid"
        ), {"mid": mob_id})
        cfg = config.mappings().first()
        if not cfg or not cfg["long_term_enabled"]:
            return ""

        result = await self._session.execute(text(
            "SELECT content, relevance_score"
            " FROM generator.agent_memories"
            " WHERE workspace_id = :mid AND category = 'mob_knowledge'"
            "   AND (expires_at IS NULL OR expires_at > NOW())"
            " ORDER BY relevance_score DESC, last_accessed_at DESC"
        ), {"mid": mob_id})

        memories = []
        total_tokens = 0
        for row in result.mappings():
            est_tokens = len(row["content"]) // 4
            if total_tokens + est_tokens > token_budget:
                break
            memories.append(f"- {row['content']}")
            total_tokens += est_tokens

        return "\n".join(memories)

    async def store_mob_design_note(
        self, mob_id: str, user_id: str, content: str, relevance_score: float = 0.8,
    ) -> str:
        """Store a design note for a MOB — captures purpose, constraints, learnings."""
        import uuid
        memory_id = str(uuid.uuid4())
        token_count = len(content) // 4

        await self._session.execute(text(
            "INSERT INTO generator.agent_memories"
            " (id, user_id, workspace_id, category, content, relevance_score, token_count)"
            " VALUES (:id, :uid, :mid, 'mob_knowledge', :content, :score, :tokens)"
        ), {
            "id": memory_id, "uid": user_id, "mid": mob_id,
            "content": content, "score": relevance_score, "tokens": token_count,
        })
        await self._session.commit()
        return memory_id

    # ── Agent persona memories ─────────────────────────────────────────

    async def _get_persona_memories(self, user_id: str, workspace_id: str, token_budget: int) -> str:
        """Get workspace-scoped agent memories (existing behavior)."""
        result = await self._session.execute(text(
            "SELECT content, category, relevance_score"
            " FROM generator.agent_memories"
            " WHERE user_id = :uid AND workspace_id = :wid"
            "   AND category != 'mob_knowledge'"
            "   AND (expires_at IS NULL OR expires_at > NOW())"
            " ORDER BY relevance_score DESC, last_accessed_at DESC"
        ), {"uid": user_id, "wid": workspace_id})

        memories = []
        total_tokens = 0
        for row in result.mappings():
            est_tokens = len(row["content"]) // 4
            if total_tokens + est_tokens > token_budget:
                break
            memories.append(f"- [{row['category']}] {row['content']}")
            total_tokens += est_tokens

        # Update last_accessed_at for retrieved memories
        if memories:
            await self._session.execute(text(
                "UPDATE generator.agent_memories SET last_accessed_at = NOW()"
                " WHERE user_id = :uid AND workspace_id = :wid"
                "   AND category != 'mob_knowledge'"
                " AND (expires_at IS NULL OR expires_at > NOW())"
            ), {"uid": user_id, "wid": workspace_id})
            await self._session.commit()

        return "\n".join(memories)

    async def store_agent_memory(
        self, user_id: str, workspace_id: str, category: str,
        content: str, relevance_score: float = 0.8,
    ) -> str:
        """Store a persona-level memory."""
        import uuid
        memory_id = str(uuid.uuid4())
        token_count = len(content) // 4

        await self._session.execute(text(
            "INSERT INTO generator.agent_memories"
            " (id, user_id, workspace_id, category, content, relevance_score, token_count)"
            " VALUES (:id, :uid, :wid, :cat, :content, :score, :tokens)"
        ), {
            "id": memory_id, "uid": user_id, "wid": workspace_id,
            "cat": category, "content": content,
            "score": relevance_score, "tokens": token_count,
        })
        await self._session.commit()
        return memory_id

    # ── Capacity management ────────────────────────────────────────────

    async def enforce_capacity(self, mob_id: str) -> int:
        """Enforce MOB memory capacity limits. Returns count of evicted memories."""
        config = await self._session.execute(text(
            "SELECT max_capacity_tokens FROM mobs.mob_memory_configs WHERE mob_id = :mid"
        ), {"mid": mob_id})
        cfg = config.mappings().first()
        if not cfg:
            return 0

        max_tokens = cfg["max_capacity_tokens"]

        # Check current usage
        usage = await self._session.execute(text(
            "SELECT COALESCE(SUM(token_count), 0) as total"
            " FROM generator.agent_memories"
            " WHERE workspace_id = :mid AND category = 'mob_knowledge'"
        ), {"mid": mob_id})
        total = usage.scalar() or 0

        if total <= max_tokens:
            return 0

        # Evict lowest-relevance memories until under budget
        excess = total - max_tokens
        evicted = 0
        candidates = await self._session.execute(text(
            "SELECT id, token_count FROM generator.agent_memories"
            " WHERE workspace_id = :mid AND category = 'mob_knowledge'"
            " ORDER BY relevance_score ASC, last_accessed_at ASC"
        ), {"mid": mob_id})

        tokens_freed = 0
        ids_to_delete = []
        for row in candidates.mappings():
            ids_to_delete.append(row["id"])
            tokens_freed += row["token_count"] or 0
            evicted += 1
            if tokens_freed >= excess:
                break

        if ids_to_delete:
            # Delete in batch
            for mid in ids_to_delete:
                await self._session.execute(text(
                    "DELETE FROM generator.agent_memories WHERE id = :id"
                ), {"id": mid})
            await self._session.commit()

        logger.info("Evicted %d MOB memories for mob %s (freed %d tokens)", evicted, mob_id, tokens_freed)
        return evicted
