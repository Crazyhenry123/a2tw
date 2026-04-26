"""Cedar Policy Compiler — translates guardrail rules, agent boundaries,
and mob whitelists into Cedar policy text, and manages harness.cedar_policies rows."""

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class CedarPolicyCompiler:
    def __init__(self, session: AsyncSession):
        self.session = session

    # ------------------------------------------------------------------
    # Compilation: guardrail rules JSONB -> Cedar text
    # ------------------------------------------------------------------

    async def compile_from_guardrail(self, session: AsyncSession, guardrail_id: str) -> dict:
        """Read guardrail_configs.rules JSONB, generate Cedar text, store in harness.cedar_policies."""
        result = await session.execute(
            text("SELECT id, rules FROM guardrails.guardrail_configs WHERE id = :id"),
            {"id": guardrail_id},
        )
        row = result.mappings().first()
        if not row:
            raise ValueError(f"Guardrail {guardrail_id} not found")

        rules = row["rules"] if isinstance(row["rules"], dict) else json.loads(row["rules"])
        cedar_text = _compile_rules_to_cedar(rules)

        return await self.create_policy(
            session,
            cedar_text=cedar_text,
            scope_level="organization",
            scope_id=None,
            guardrail_id=guardrail_id,
        )

    async def compile_from_boundaries(self, session: AsyncSession, agent_id: str) -> dict:
        """Read agents.agent_harnesses boundaries, generate Cedar forbid rules."""
        result = await session.execute(
            text(
                "SELECT ah.boundaries FROM agents.agent_harnesses ah WHERE ah.agent_id = :aid"
            ),
            {"aid": agent_id},
        )
        row = result.mappings().first()
        if not row:
            raise ValueError(f"Agent harness for agent {agent_id} not found")

        boundaries = row["boundaries"] if isinstance(row["boundaries"], dict) else json.loads(row["boundaries"])
        cedar_text = _compile_boundaries_to_cedar(boundaries, agent_id)

        return await self.create_policy(
            session,
            cedar_text=cedar_text,
            scope_level="agent",
            scope_id=agent_id,
        )

    async def compile_from_whitelist(self, session: AsyncSession, mob_id: str) -> dict:
        """Read mobs.mob_sandbox_configs tool_whitelist, generate Cedar permit rules."""
        result = await session.execute(
            text(
                "SELECT msc.tool_whitelist FROM mobs.mob_sandbox_configs msc WHERE msc.mob_id = :mid"
            ),
            {"mid": mob_id},
        )
        row = result.mappings().first()
        if not row:
            raise ValueError(f"Mob sandbox config for mob {mob_id} not found")

        whitelist = row["tool_whitelist"]
        if isinstance(whitelist, str):
            whitelist = json.loads(whitelist)
        if not isinstance(whitelist, list):
            whitelist = []

        cedar_text = _compile_whitelist_to_cedar(whitelist, mob_id)

        return await self.create_policy(
            session,
            cedar_text=cedar_text,
            scope_level="mob",
            scope_id=mob_id,
        )

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    async def create_policy(
        self,
        session: AsyncSession,
        cedar_text: str,
        scope_level: str,
        scope_id: str | None,
        guardrail_id: str | None = None,
    ) -> dict:
        """Insert a new row into harness.cedar_policies."""
        policy_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        await session.execute(
            text(
                "INSERT INTO harness.cedar_policies"
                " (id, guardrail_id, cedar_text, scope_level, scope_id, version, status, compiled_at)"
                " VALUES (:id, :gid, :cedar, :scope_level, :scope_id, 1, 'draft', :now)"
            ),
            {
                "id": policy_id,
                "gid": guardrail_id,
                "cedar": cedar_text,
                "scope_level": scope_level,
                "scope_id": scope_id,
                "now": now,
            },
        )
        await session.commit()
        return await self.get_policy(session, policy_id)

    async def get_policy(self, session: AsyncSession, policy_id: str) -> dict | None:
        """Select a single cedar policy by ID."""
        result = await session.execute(
            text("SELECT * FROM harness.cedar_policies WHERE id = :id"),
            {"id": policy_id},
        )
        row = result.mappings().first()
        if not row:
            return None
        return _row_to_dict(row)

    async def list_policies(
        self,
        session: AsyncSession,
        scope_level: str | None = None,
        status: str | None = None,
        department: str | None = None,
    ) -> list[dict]:
        """List cedar policies with optional filters.

        Args:
            department: when set (level 1/2+), restrict to organization-scoped
                        policies plus department-scoped policies matching this
                        department name.
        """
        conditions: list[str] = []
        params: dict[str, Any] = {}

        # Role-based visibility filter: org + matching department
        if department:
            conditions.append(
                "(scope_level = 'organization'"
                " OR (scope_level = 'department' AND scope_id IN ("
                "     SELECT CAST(id AS text) FROM identity.departments WHERE name = :dept"
                " )))"
            )
            params["dept"] = department

        if scope_level:
            conditions.append("scope_level = :scope_level")
            params["scope_level"] = scope_level
        if status:
            conditions.append("status = :status")
            params["status"] = status

        where = f" WHERE {' AND '.join(conditions)}" if conditions else ""
        result = await session.execute(
            text(
                f"SELECT * FROM harness.cedar_policies{where}"
                " ORDER BY compiled_at DESC NULLS LAST"
            ),
            params,
        )
        return [_row_to_dict(r) for r in result.mappings()]

    async def update_policy(
        self,
        session: AsyncSession,
        policy_id: str,
        cedar_text: str | None = None,
        status: str | None = None,
    ) -> dict | None:
        """Update cedar_text and/or status on an existing policy."""
        set_clauses: list[str] = []
        params: dict[str, Any] = {"id": policy_id}
        if cedar_text is not None:
            set_clauses.append("cedar_text = :cedar")
            params["cedar"] = cedar_text
        if status is not None:
            set_clauses.append("status = :status")
            params["status"] = status
        if not set_clauses:
            return await self.get_policy(session, policy_id)

        result = await session.execute(
            text(
                f"UPDATE harness.cedar_policies SET {', '.join(set_clauses)} WHERE id = :id"
            ),
            params,
        )
        if result.rowcount == 0:
            return None
        await session.commit()
        return await self.get_policy(session, policy_id)

    async def delete_policy(self, session: AsyncSession, policy_id: str) -> bool:
        """Delete a cedar policy. Returns True if a row was deleted."""
        result = await session.execute(
            text("DELETE FROM harness.cedar_policies WHERE id = :id"),
            {"id": policy_id},
        )
        await session.commit()
        return result.rowcount > 0

    async def activate(self, session: AsyncSession, policy_id: str) -> dict | None:
        """Set policy status to 'active'."""
        return await self.update_policy(session, policy_id, status="active")

    async def deactivate(self, session: AsyncSession, policy_id: str) -> dict | None:
        """Set policy status to 'inactive'."""
        return await self.update_policy(session, policy_id, status="inactive")

    # ------------------------------------------------------------------
    # AgentCore Push
    # ------------------------------------------------------------------

    async def push_to_agentcore(
        self,
        session: AsyncSession,
        policy_id: str,
        region: str,
        endpoint_url: str | None = None,
    ) -> dict:
        """Push a Cedar policy to Amazon Bedrock AgentCore and record the remote ID."""
        from a2tw_common.clients.aws.agentcore_policy import AgentCorePolicyClient

        policy = await self.get_policy(session, policy_id)
        if not policy:
            raise ValueError(f"Policy {policy_id} not found")

        client = AgentCorePolicyClient(region=region, endpoint_url=endpoint_url)
        try:
            agentcore_policy_id = await client.create_policy(
                name=f"a2tw-cedar-{policy_id[:8]}",
                policy_type="CEDAR",
                policy_document=policy["cedar_text"],
                description=f"A2TW cedar policy {policy_id}",
            )
        finally:
            client.close()

        # Record the remote ID back on the local row
        await session.execute(
            text(
                "UPDATE harness.cedar_policies"
                " SET agentcore_policy_id = :apid, status = 'active'"
                " WHERE id = :id"
            ),
            {"apid": agentcore_policy_id, "id": policy_id},
        )
        await session.commit()
        logger.info("Pushed policy %s to AgentCore: %s", policy_id, agentcore_policy_id)
        return await self.get_policy(session, policy_id)


# ── Cedar text generators ─────────────────────────────────────────


def _compile_rules_to_cedar(rules: dict) -> str:
    """Convert a guardrail rules JSONB dict into Cedar policy text."""
    statements: list[str] = []

    # prohibited_actions -> forbid invoke_tool
    prohibited = rules.get("prohibited_actions")
    if prohibited and isinstance(prohibited, list):
        actions_str = ", ".join(f'"{a}"' for a in prohibited)
        statements.append(
            f'forbid(principal, action == Action::"invoke_tool", resource)\n'
            f"  when {{ resource.toolName in [{actions_str}] }};"
        )

    # tool_whitelist -> permit invoke_tool
    whitelist = rules.get("tool_whitelist")
    if whitelist and isinstance(whitelist, list):
        tools_str = ", ".join(f'"{t}"' for t in whitelist)
        statements.append(
            f'permit(principal, action == Action::"invoke_tool", resource)\n'
            f"  when {{ resource.toolName in [{tools_str}] }};"
        )

    # denied_topics -> forbid discuss_topic (one rule per topic)
    denied_topics = rules.get("denied_topics")
    if denied_topics and isinstance(denied_topics, list):
        for topic in denied_topics:
            topic_name = topic if isinstance(topic, str) else topic.get("name", "")
            if topic_name:
                statements.append(
                    f'forbid(principal, action == Action::"discuss_topic", resource)\n'
                    f'  when {{ resource.topicName == "{topic_name}" }};'
                )

    # content_filters -> forbid generate_content
    content_filters = rules.get("content_filters")
    if content_filters and isinstance(content_filters, list):
        categories: list[str] = []
        strengths: set[str] = set()
        for cf in content_filters:
            if isinstance(cf, dict):
                cat = cf.get("type", "")
                if cat:
                    categories.append(cat)
                for s in (cf.get("input_strength"), cf.get("output_strength")):
                    if s and s != "NONE":
                        strengths.add(s)
            elif isinstance(cf, str):
                categories.append(cf)
        if categories:
            cats_str = ", ".join(f'"{c}"' for c in categories)
            strengths_str = ", ".join(f'"{s}"' for s in sorted(strengths)) if strengths else '"HIGH", "MEDIUM"'
            statements.append(
                f'forbid(principal, action == Action::"generate_content", resource)\n'
                f"  when {{ resource.contentCategory in [{cats_str}]"
                f" && resource.filterStrength in [{strengths_str}] }};"
            )

    # pii_detection -> forbid output_content
    pii = rules.get("pii_detection")
    if pii:
        statements.append(
            'forbid(principal, action == Action::"output_content", resource)\n'
            "  when { resource.containsPII == true };"
        )

    # Also check sensitive_info_filters as alternate PII source
    sensitive = rules.get("sensitive_info_filters")
    if sensitive and not pii:
        pii_entities = sensitive.get("pii_entities", []) if isinstance(sensitive, dict) else []
        if pii_entities:
            statements.append(
                'forbid(principal, action == Action::"output_content", resource)\n'
                "  when { resource.containsPII == true };"
            )

    return "\n\n".join(statements) if statements else "// No rules to compile"


def _compile_boundaries_to_cedar(boundaries: dict, agent_id: str) -> str:
    """Convert agent harness boundaries into Cedar forbid rules."""
    statements: list[str] = []

    # Forbidden tools
    forbidden_tools = boundaries.get("forbidden_tools", [])
    if forbidden_tools:
        tools_str = ", ".join(f'"{t}"' for t in forbidden_tools)
        statements.append(
            f'// Agent {agent_id} boundary: forbidden tools\n'
            f'forbid(principal, action == Action::"invoke_tool", resource)\n'
            f"  when {{ resource.toolName in [{tools_str}] }};"
        )

    # Forbidden actions (broader than tools)
    forbidden_actions = boundaries.get("forbidden_actions", [])
    if forbidden_actions:
        actions_str = ", ".join(f'"{a}"' for a in forbidden_actions)
        statements.append(
            f'// Agent {agent_id} boundary: forbidden actions\n'
            f'forbid(principal, action == Action::"invoke_tool", resource)\n'
            f"  when {{ resource.toolName in [{actions_str}] }};"
        )

    # Forbidden topics
    forbidden_topics = boundaries.get("forbidden_topics", [])
    if forbidden_topics:
        for topic in forbidden_topics:
            t = topic if isinstance(topic, str) else topic.get("name", "")
            if t:
                statements.append(
                    f'// Agent {agent_id} boundary: forbidden topic\n'
                    f'forbid(principal, action == Action::"discuss_topic", resource)\n'
                    f'  when {{ resource.topicName == "{t}" }};'
                )

    # Max token limit (informational comment + forbid)
    max_tokens = boundaries.get("max_output_tokens")
    if max_tokens:
        statements.append(
            f"// Agent {agent_id} boundary: max output tokens = {max_tokens}\n"
            f'forbid(principal, action == Action::"output_content", resource)\n'
            f"  when {{ resource.tokenCount > {max_tokens} }};"
        )

    return "\n\n".join(statements) if statements else f"// No boundaries for agent {agent_id}"


def _compile_whitelist_to_cedar(whitelist: list, mob_id: str) -> str:
    """Convert mob tool whitelist into Cedar permit rules."""
    if not whitelist:
        return f"// No tool whitelist for mob {mob_id}"

    tools_str = ", ".join(f'"{t}"' for t in whitelist)
    return (
        f"// Mob {mob_id} tool whitelist\n"
        f'permit(principal, action == Action::"invoke_tool", resource)\n'
        f"  when {{ resource.toolName in [{tools_str}] }};"
    )


def _row_to_dict(row) -> dict:
    """Convert a harness.cedar_policies row to a response dict."""
    return {
        "id": str(row["id"]),
        "guardrail_id": str(row["guardrail_id"]) if row["guardrail_id"] else None,
        "cedar_text": row["cedar_text"],
        "policy_store_id": row["policy_store_id"] if row.get("policy_store_id") else None,
        "agentcore_policy_id": row["agentcore_policy_id"] if row.get("agentcore_policy_id") else None,
        "scope_level": row["scope_level"],
        "scope_id": str(row["scope_id"]) if row["scope_id"] else None,
        "version": row["version"],
        "status": row["status"],
        "compiled_at": row["compiled_at"],
        "compiled_by": str(row["compiled_by"]) if row.get("compiled_by") else None,
    }
