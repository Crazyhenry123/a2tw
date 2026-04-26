"""Tool-call Policy Gate — evaluates every tool invocation against layered policies.

Writes decisions to harness.tool_call_decisions (first-ever usage of this table).
"""

import json
import logging
import re
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class PolicyGate:
    """Evaluates tool call requests against Cedar policies, sandbox whitelists, and agent boundaries.

    Decision logic (layered, most restrictive wins):
    1. Agent boundaries: check agents.agent_harnesses.boundaries.prohibited_actions
    2. MOB sandbox: check mobs.mob_sandbox_configs.tool_whitelist (if non-empty, tool must be in list)
    3. Cedar policies: check harness.cedar_policies (status='active', matching scope hierarchy)
    4. If all pass -> ALLOW

    Every evaluation is logged to harness.tool_call_decisions for audit trail.
    """

    async def evaluate_tool_call(
        self,
        session: AsyncSession,
        agent_id: str,
        session_id: str | None,
        mob_id: str | None,
        tool_name: str,
        tool_args: dict | None = None,
    ) -> dict:
        """Evaluate whether a tool call should be allowed.

        Returns: {
            "decision": "ALLOW"|"DENY"|"DEFER"|"STEP_UP"|"MODIFY",
            "decision_id": "uuid",
            "policy_ids": ["uuid", ...],
            "reason": "string or None",
            "modified_args": {} or None,
            "latency_ms": int
        }
        """
        start = time.monotonic()

        decision = "ALLOW"
        policy_ids: list[str] = []
        reason: str | None = None

        # Layer 1: Agent boundaries
        try:
            boundaries = await self._load_agent_boundaries(session, agent_id)
            prohibited = boundaries.get("prohibited_actions", [])
            if tool_name in prohibited:
                decision = "DENY"
                reason = f"Tool '{tool_name}' prohibited by agent harness boundary"
        except Exception:
            logger.warning("Failed to load agent boundaries for %s", agent_id, exc_info=True)

        # Layer 2: MOB sandbox (only if mob_id provided and not already denied)
        if decision == "ALLOW" and mob_id:
            try:
                whitelist = await self._load_mob_whitelist(session, mob_id)
                if whitelist and tool_name not in whitelist:
                    decision = "DENY"
                    reason = f"Tool '{tool_name}' not in MOB sandbox whitelist"
            except Exception:
                logger.warning("Failed to load MOB whitelist for %s", mob_id, exc_info=True)

        # Layer 3: Cedar policies (only if not already denied)
        if decision == "ALLOW":
            try:
                policies = await self._load_active_policies(session, agent_id, mob_id)
                if policies:
                    cedar_decision, cedar_policy_ids, cedar_reason = await self._evaluate_cedar_policies(
                        policies, tool_name, tool_args,
                    )
                    if cedar_decision != "ALLOW":
                        decision = cedar_decision
                        policy_ids = cedar_policy_ids
                        reason = cedar_reason
            except Exception:
                logger.warning("Failed to evaluate Cedar policies", exc_info=True)

        # Log decision
        latency_ms = int((time.monotonic() - start) * 1000)
        decision_id = await self._log_decision(
            session, agent_id, session_id, mob_id,
            tool_name, tool_args, decision, policy_ids, reason, latency_ms,
        )

        return {
            "decision": decision,
            "decision_id": decision_id,
            "policy_ids": policy_ids,
            "reason": reason,
            "modified_args": None,
            "latency_ms": latency_ms,
        }

    async def _load_agent_boundaries(self, session: AsyncSession, agent_id: str) -> dict:
        """Load prohibited_actions from agent harness."""
        result = await session.execute(
            text("SELECT boundaries FROM agents.agent_harnesses WHERE agent_id = :aid"),
            {"aid": agent_id},
        )
        row = result.mappings().first()
        if not row or not row["boundaries"]:
            return {}
        boundaries = row["boundaries"]
        if isinstance(boundaries, str):
            boundaries = json.loads(boundaries)
        return boundaries

    async def _load_mob_whitelist(self, session: AsyncSession, mob_id: str) -> list[str]:
        """Load tool_whitelist from MOB sandbox config."""
        result = await session.execute(
            text("SELECT tool_whitelist FROM mobs.mob_sandbox_configs WHERE mob_id = :mid"),
            {"mid": mob_id},
        )
        row = result.mappings().first()
        if not row or not row["tool_whitelist"]:
            return []
        whitelist = row["tool_whitelist"]
        if isinstance(whitelist, str):
            whitelist = json.loads(whitelist)
        return whitelist

    async def _load_active_policies(
        self, session: AsyncSession, agent_id: str, mob_id: str | None,
    ) -> list[dict]:
        """Load active Cedar policies for the scope hierarchy.

        Scope order: agent -> mob -> workspace -> organization.
        """
        conditions = ["status = 'active'"]
        scope_parts = ["(scope_level = 'agent' AND scope_id = :agent_id)"]
        params: dict = {"agent_id": agent_id}

        if mob_id:
            scope_parts.append("(scope_level = 'mob' AND scope_id = :mob_id)")
            params["mob_id"] = mob_id

        scope_parts.append("scope_level IN ('workspace', 'organization')")
        conditions.append(f"({' OR '.join(scope_parts)})")

        where = " AND ".join(conditions)
        result = await session.execute(
            text(
                f"SELECT id, cedar_text, scope_level, scope_id, guardrail_id"
                f" FROM harness.cedar_policies WHERE {where}"
                f" ORDER BY CASE scope_level"
                f"   WHEN 'agent' THEN 1"
                f"   WHEN 'mob' THEN 2"
                f"   WHEN 'workspace' THEN 3"
                f"   WHEN 'organization' THEN 4"
                f"   ELSE 5 END"
            ),
            params,
        )
        return [
            {
                "id": str(r["id"]),
                "cedar_text": r["cedar_text"],
                "scope_level": r["scope_level"],
                "scope_id": str(r["scope_id"]) if r["scope_id"] else None,
                "guardrail_id": str(r["guardrail_id"]) if r["guardrail_id"] else None,
            }
            for r in result.mappings()
        ]

    async def _evaluate_cedar_policies(
        self, policies: list[dict], tool_name: str, tool_args: dict | None,
    ) -> tuple[str, list[str], str | None]:
        """Evaluate tool call against Cedar policies.

        Simple pattern matching approach for Phase 1:
        - Parse cedar_text for forbid rules containing tool_name
        - If any forbid matches, return DENY
        - Return (decision, matching_policy_ids, reason)
        """
        matching_ids: list[str] = []

        for policy in policies:
            cedar_text = policy.get("cedar_text", "")
            if not cedar_text:
                continue

            # Look for forbid blocks that reference this tool name.
            # Pattern: forbid ... when { ... "<tool_name>" ... }
            # Also match forbid(...) blocks containing the tool name.
            forbid_blocks = re.findall(
                r"forbid\s*\([^)]*\)\s*(?:when\s*)?{[^}]*}",
                cedar_text,
                re.IGNORECASE | re.DOTALL,
            )
            for block in forbid_blocks:
                if tool_name in block:
                    matching_ids.append(policy["id"])
                    break

        if matching_ids:
            return (
                "DENY",
                matching_ids,
                f"Tool '{tool_name}' forbidden by Cedar policy",
            )

        return ("ALLOW", [], None)

    async def _log_decision(
        self,
        session: AsyncSession,
        agent_id: str,
        session_id: str | None,
        mob_id: str | None,
        tool_name: str,
        tool_args: dict | None,
        decision: str,
        policy_ids: list[str],
        reason: str | None,
        latency_ms: int,
    ) -> str:
        """INSERT INTO harness.tool_call_decisions."""
        decision_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)

        await session.execute(
            text(
                "INSERT INTO harness.tool_call_decisions"
                " (id, agent_id, session_id, mob_id, tool_name, tool_args,"
                "  decision, policy_ids, reason, latency_ms, decided_at)"
                " VALUES (:id, :agent_id, :session_id, :mob_id, :tool_name, :tool_args,"
                "  :decision, :policy_ids, :reason, :latency_ms, :decided_at)"
            ),
            {
                "id": decision_id,
                "agent_id": agent_id,
                "session_id": session_id,
                "mob_id": mob_id,
                "tool_name": tool_name,
                "tool_args": json.dumps(tool_args) if tool_args else None,
                "decision": decision,
                "policy_ids": policy_ids if policy_ids else None,
                "reason": reason,
                "latency_ms": latency_ms,
                "decided_at": now,
            },
        )
        await session.commit()

        logger.info(
            "Policy gate decision: id=%s tool=%s decision=%s latency=%dms",
            decision_id, tool_name, decision, latency_ms,
        )
        return decision_id

    # ------------------------------------------------------------------
    # Query helpers (for router GET endpoints)
    # ------------------------------------------------------------------

    async def list_decisions(
        self,
        session: AsyncSession,
        agent_id: str | None = None,
        session_id: str | None = None,
        decision: str | None = None,
        limit: int = 50,
        department: str | None = None,
        user_id: str | None = None,
    ) -> list[dict]:
        """List recent tool-call decisions with optional role-based filtering.

        Args:
            department: restrict to decisions for agents owned by users in this department (level 1)
            user_id:    restrict to decisions for agents owned by this user (level 2+)
        """
        cols = ("d.id, d.agent_id, d.session_id, d.mob_id, d.tool_name, d.tool_args,"
                " d.decision, d.policy_ids, d.reason, d.latency_ms, d.decided_at")
        conditions: list[str] = []
        params: dict = {"limit": min(limit, 200)}

        if user_id:
            # Regular user: join to agents to filter by owner
            base = (f"SELECT {cols} FROM harness.tool_call_decisions d"
                    " JOIN agents.agents a ON a.id = d.agent_id"
                    " WHERE a.user_id = :uid")
            params["uid"] = user_id
        elif department:
            # Dept admin: join to agents + users to filter by department
            base = (f"SELECT {cols} FROM harness.tool_call_decisions d"
                    " JOIN agents.agents a ON a.id = d.agent_id"
                    " JOIN identity.users u ON u.id = a.user_id"
                    " WHERE u.department = :dept")
            params["dept"] = department
        else:
            # Global admin: no role filter
            base = f"SELECT {cols} FROM harness.tool_call_decisions d WHERE 1=1"

        if agent_id:
            conditions.append("d.agent_id = :agent_id")
            params["agent_id"] = agent_id
        if session_id:
            conditions.append("d.session_id = :session_id")
            params["session_id"] = session_id
        if decision:
            conditions.append("d.decision = :decision")
            params["decision"] = decision

        extra_where = (" AND " + " AND ".join(conditions)) if conditions else ""
        result = await session.execute(
            text(f"{base}{extra_where} ORDER BY d.decided_at DESC LIMIT :limit"),
            params,
        )
        return [_unpack_decision(r) for r in result.mappings()]

    async def get_decision(self, session: AsyncSession, decision_id: str) -> dict | None:
        """Get a single tool-call decision by ID."""
        result = await session.execute(
            text(
                "SELECT id, agent_id, session_id, mob_id, tool_name, tool_args,"
                " decision, policy_ids, reason, latency_ms, decided_at"
                " FROM harness.tool_call_decisions WHERE id = :id"
            ),
            {"id": decision_id},
        )
        row = result.mappings().first()
        if not row:
            return None
        return _unpack_decision(row)

    async def check_decision_visibility(
        self,
        session: AsyncSession,
        decision: dict,
        user_id: str,
        department: str,
        role_level: int,
    ) -> bool:
        """Check whether a non-global user can see a specific decision.

        Level 1 (dept admin): agent must be owned by a user in their department.
        Level 2+ (regular):   agent must be owned by them directly.
        """
        agent_id = decision.get("agent_id")
        if not agent_id:
            return False

        if role_level == 1:
            result = await session.execute(
                text(
                    "SELECT 1 FROM agents.agents a"
                    " JOIN identity.users u ON u.id = a.user_id"
                    " WHERE a.id = :aid AND u.department = :dept"
                ),
                {"aid": agent_id, "dept": department},
            )
            return result.first() is not None
        else:
            # Level 2+
            result = await session.execute(
                text(
                    "SELECT 1 FROM agents.agents a"
                    " WHERE a.id = :aid AND a.user_id = :uid"
                ),
                {"aid": agent_id, "uid": user_id},
            )
            return result.first() is not None


def _unpack_decision(r) -> dict:
    """Convert a DB row from harness.tool_call_decisions to a response dict."""
    tool_args = r["tool_args"]
    if isinstance(tool_args, str):
        tool_args = json.loads(tool_args)

    policy_ids = r["policy_ids"]
    if policy_ids is None:
        policy_ids = []
    else:
        policy_ids = [str(pid) for pid in policy_ids]

    return {
        "id": str(r["id"]),
        "agent_id": str(r["agent_id"]),
        "session_id": str(r["session_id"]) if r["session_id"] else None,
        "mob_id": str(r["mob_id"]) if r["mob_id"] else None,
        "tool_name": r["tool_name"],
        "tool_args": tool_args,
        "decision": r["decision"],
        "policy_ids": policy_ids,
        "reason": r["reason"],
        "latency_ms": r["latency_ms"],
        "decided_at": r["decided_at"].isoformat() if hasattr(r["decided_at"], "isoformat") else str(r["decided_at"]),
    }
