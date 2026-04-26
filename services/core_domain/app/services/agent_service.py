"""Agent CRUD operations using raw SQL against the agents schema."""

from __future__ import annotations

import json
import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class AgentService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ------------------------------------------------------------------
    # Create
    # ------------------------------------------------------------------

    async def create_agent(
        self, user_id: str, data: dict, department: str | None = None, role_level: int = 2,
    ) -> dict:
        # Check model authorization if department provided
        if department:
            from a2tw_common.resource_auth import check_resource_authorized
            model_id = data.get("model_id", "anthropic.claude-sonnet-4-6-v1")
            await check_resource_authorized(self.session, "model", model_id, department, role_level=role_level)

        result = await self.session.execute(
            text(
                "INSERT INTO agents.agents"
                " (user_id, name, description, role_type, model_id, system_prompt, status)"
                " VALUES (:uid, :name, :desc, CAST(:role AS agents.agent_role_type),"
                "  :model, :prompt, 'draft'::agents.agent_status)"
                " RETURNING id"
            ),
            {
                "uid": user_id,
                "name": data["name"],
                "desc": data.get("description", ""),
                "role": data.get("role_type", "custom"),
                "model": data.get("model_id", "anthropic.claude-sonnet-4-6-v1"),
                "prompt": data.get("system_prompt") or "",
            },
        )
        agent_id = str(result.mappings().first()["id"])

        # Create default harness (or from template harness)
        harness = data.get("harness", {})
        await self.session.execute(
            text(
                "INSERT INTO agents.agent_harnesses"
                " (agent_id, input_spec, output_spec, tool_failure, timeout, boundaries)"
                " VALUES (:aid, CAST(:inp AS jsonb), CAST(:out AS jsonb), CAST(:tf AS jsonb), CAST(:to AS jsonb), CAST(:bd AS jsonb))"
            ),
            {
                "aid": agent_id,
                "inp": json.dumps(harness.get("input_spec", {})),
                "out": json.dumps(harness.get("output_spec", {})),
                "tf": json.dumps(harness.get("tool_failure", {})),
                "to": json.dumps(harness.get("timeout", {})),
                "bd": json.dumps(harness.get("boundaries", {})),
            },
        )

        # Bind skills if provided
        for skill_id in (data.get("skill_ids") or []):
            await self.session.execute(
                text(
                    "INSERT INTO agents.agent_skill_bindings (agent_id, skill_id)"
                    " VALUES (:aid, :sid) ON CONFLICT DO NOTHING"
                ),
                {"aid": agent_id, "sid": skill_id},
            )

        await self.session.commit()
        return await self.get_agent(agent_id)

    # ------------------------------------------------------------------
    # Read
    # ------------------------------------------------------------------

    async def get_agent(
        self,
        agent_id: str,
        user_id: str | None = None,
        role_level: int | None = None,
    ) -> dict | None:
        # Build query with optional ownership filter
        q = (
            "SELECT id, user_id, name, description, role_type, model_id,"
            " system_prompt, status, created_at, updated_at"
            " FROM agents.agents WHERE id = :aid"
        )
        params: dict = {"aid": agent_id}

        if user_id is not None and role_level is not None and role_level > 1:
            q += " AND user_id = :uid"
            params["uid"] = user_id

        result = await self.session.execute(text(q), params)
        row = result.mappings().first()
        if not row:
            return None

        # Fetch harness
        harness_result = await self.session.execute(
            text(
                "SELECT input_spec, output_spec, tool_failure, timeout, boundaries"
                " FROM agents.agent_harnesses WHERE agent_id = :aid"
            ),
            {"aid": agent_id},
        )
        harness_row = harness_result.mappings().first()

        # Fetch skill bindings with names — skills can be UUID (from skills.skills)
        # or string ID (from governance.authorized_resources catalog)
        skills_result = await self.session.execute(
            text(
                "SELECT b.skill_id,"
                "  COALESCE(s.name, ar.resource_name, b.skill_id) AS skill_name"
                " FROM agents.agent_skill_bindings b"
                " LEFT JOIN skills.skills s ON b.skill_id = s.id::text"
                " LEFT JOIN governance.authorized_resources ar"
                "   ON ar.resource_type = 'skill' AND ar.resource_id = b.skill_id"
                " WHERE b.agent_id = :aid"
            ),
            {"aid": agent_id},
        )
        skills = [
            {"skill_id": str(r["skill_id"]), "name": r["skill_name"] or ""}
            for r in skills_result.mappings()
        ]

        harness = None
        if harness_row:
            harness = {
                "input_spec": harness_row["input_spec"],
                "output_spec": harness_row["output_spec"],
                "tool_failure": harness_row["tool_failure"],
                "timeout": harness_row["timeout"],
                "boundaries": harness_row["boundaries"],
            }

        return _agent_row_to_dict(row, skills=skills, harness=harness)

    async def list_agents(
        self,
        user_id: str,
        status: str | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[dict], int]:
        where_clauses = ["user_id = :uid"]
        params: dict = {"uid": user_id, "offset": offset, "limit": limit}

        if status:
            where_clauses.append("status = CAST(:status AS agents.agent_status)")
            params["status"] = status

        where = " AND ".join(where_clauses)

        count_r = await self.session.execute(
            text(f"SELECT COUNT(*) FROM agents.agents WHERE {where}"),
            params,
        )
        total = count_r.scalar()

        result = await self.session.execute(
            text(
                f"SELECT id, user_id, name, description, role_type, model_id,"
                f" system_prompt, status, created_at, updated_at"
                f" FROM agents.agents WHERE {where}"
                f" ORDER BY created_at DESC OFFSET :offset LIMIT :limit"
            ),
            params,
        )

        agents = []
        for row in result.mappings():
            aid = str(row["id"])
            sk_r = await self.session.execute(
                text(
                    "SELECT b.skill_id,"
                    "  COALESCE(s.name, ar.resource_name, b.skill_id) AS skill_name"
                    " FROM agents.agent_skill_bindings b"
                    " LEFT JOIN skills.skills s ON b.skill_id = s.id::text"
                    " LEFT JOIN governance.authorized_resources ar"
                    "   ON ar.resource_type = 'skill' AND ar.resource_id = b.skill_id"
                    " WHERE b.agent_id = :aid"
                ),
                {"aid": aid},
            )
            skills = [
                {"skill_id": str(r["skill_id"]), "name": r["skill_name"] or ""}
                for r in sk_r.mappings()
            ]
            agents.append(_agent_row_to_dict(row, skills=skills))
        return agents, total

    # ------------------------------------------------------------------
    # Update
    # ------------------------------------------------------------------

    async def update_agent(self, agent_id: str, user_id: str, data: dict) -> dict | None:
        fields = {k: v for k, v in data.items() if v is not None}
        if not fields:
            return await self.get_agent(agent_id, user_id=user_id, role_level=2)

        set_parts = []
        params = {"aid": agent_id, "uid": user_id}
        for k, v in fields.items():
            if k == "status":
                set_parts.append(f"status = CAST(:{k} AS agents.agent_status)")
            elif k == "role_type":
                set_parts.append(f"role_type = CAST(:{k} AS agents.agent_role_type)")
            else:
                set_parts.append(f"{k} = :{k}")
            params[k] = v

        set_clause = ", ".join(set_parts)
        result = await self.session.execute(
            text(
                f"UPDATE agents.agents SET {set_clause}, updated_at = NOW()"
                f" WHERE id = :aid AND user_id = :uid"
                f" RETURNING id"
            ),
            params,
        )
        await self.session.commit()
        if result.rowcount == 0:
            return None
        return await self.get_agent(agent_id)

    # ------------------------------------------------------------------
    # Delete
    # ------------------------------------------------------------------

    async def delete_agent(self, agent_id: str, user_id: str) -> bool:
        result = await self.session.execute(
            text(
                "DELETE FROM agents.agents WHERE id = :aid AND user_id = :uid"
                " RETURNING id"
            ),
            {"aid": agent_id, "uid": user_id},
        )
        await self.session.commit()
        return result.rowcount > 0

    # ------------------------------------------------------------------
    # Skills
    # ------------------------------------------------------------------

    async def bind_skills(
        self,
        agent_id: str,
        skill_ids: list[str],
        user_id: str | None = None,
        role_level: int | None = None,
        department: str | None = None,
    ) -> dict | None:
        # Verify ownership before modifying bindings
        if user_id is not None and role_level is not None:
            from a2tw_common.ownership import verify_ownership

            await verify_ownership(
                self.session,
                table="agents.agents",
                id_column="id",
                resource_id=agent_id,
                user_id=user_id,
                role_level=role_level,
            )

        # Check skill authorization for each skill
        if department and skill_ids:
            from a2tw_common.resource_auth import check_resource_authorized
            rl = role_level if role_level is not None else 2
            for sid in skill_ids:
                await check_resource_authorized(self.session, "skill", sid, department, role_level=rl)

        await self.session.execute(
            text("DELETE FROM agents.agent_skill_bindings WHERE agent_id = :aid"),
            {"aid": agent_id},
        )
        for sid in skill_ids:
            await self.session.execute(
                text(
                    "INSERT INTO agents.agent_skill_bindings (agent_id, skill_id)"
                    " VALUES (:aid, :sid) ON CONFLICT DO NOTHING"
                ),
                {"aid": agent_id, "sid": sid},
            )
        await self.session.commit()
        return await self.get_agent(agent_id)

    # ------------------------------------------------------------------
    # Harness
    # ------------------------------------------------------------------

    async def update_harness(
        self,
        agent_id: str,
        harness: dict,
        user_id: str | None = None,
        role_level: int | None = None,
    ) -> dict | None:
        # Verify ownership before modifying harness
        if user_id is not None and role_level is not None:
            from a2tw_common.ownership import verify_ownership

            await verify_ownership(
                self.session,
                table="agents.agents",
                id_column="id",
                resource_id=agent_id,
                user_id=user_id,
                role_level=role_level,
            )

        await self.session.execute(
            text(
                "INSERT INTO agents.agent_harnesses"
                " (agent_id, input_spec, output_spec, tool_failure, timeout, boundaries)"
                " VALUES (:aid, CAST(:inp AS jsonb), CAST(:out AS jsonb), CAST(:tf AS jsonb), CAST(:to AS jsonb), CAST(:bd AS jsonb))"
                " ON CONFLICT (agent_id) DO UPDATE SET"
                "  input_spec = CAST(:inp AS jsonb), output_spec = CAST(:out AS jsonb),"
                "  tool_failure = CAST(:tf AS jsonb), timeout = CAST(:to AS jsonb), boundaries = CAST(:bd AS jsonb)"
            ),
            {
                "aid": agent_id,
                "inp": json.dumps(harness.get("input_spec", {})),
                "out": json.dumps(harness.get("output_spec", {})),
                "tf": json.dumps(harness.get("tool_failure", {})),
                "to": json.dumps(harness.get("timeout", {})),
                "bd": json.dumps(harness.get("boundaries", {})),
            },
        )
        await self.session.commit()
        return await self.get_agent(agent_id)


def _agent_row_to_dict(
    row,
    skills: list[dict] | None = None,
    harness: dict | None = None,
) -> dict:
    return {
        "id": str(row["id"]),
        "user_id": str(row["user_id"]),
        "name": row["name"],
        "description": row["description"] or "",
        "role_type": str(row["role_type"]) if row["role_type"] else "custom",
        "model_id": row["model_id"] or "",
        "system_prompt": row["system_prompt"] or "",
        "status": str(row["status"]) if row["status"] else "draft",
        "created_at": row["created_at"].isoformat() if row["created_at"] else "",
        "updated_at": row["updated_at"].isoformat() if row["updated_at"] else "",
        "skills": skills or [],
        "harness": harness,
    }
