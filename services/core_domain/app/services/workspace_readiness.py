"""Workspace readiness checker -- scores workspace 0-100 across 4 dimensions."""

from __future__ import annotations

import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class WorkspaceReadinessChecker:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def check(self, workspace_id: str) -> dict:
        score = 0
        checks: dict = {}
        missing: list[str] = []

        # ---------------------------------------------------------------
        # Check 1: Has at least 1 MOB (+25 points)
        # ---------------------------------------------------------------
        r = await self.session.execute(
            text(
                "SELECT COUNT(*) FROM workspaces.workspace_mobs"
                " WHERE workspace_id = :wid"
            ),
            {"wid": workspace_id},
        )
        mob_count = r.scalar()
        checks["has_mobs"] = mob_count > 0
        if checks["has_mobs"]:
            score += 25
        else:
            missing.append("Add at least one MOB team to the workspace")

        # ---------------------------------------------------------------
        # Check 2: Each MOB has at least 2 agents (+25 points)
        # ---------------------------------------------------------------
        if mob_count > 0:
            r = await self.session.execute(
                text(
                    "SELECT wm.mob_id, COUNT(mm.agent_id) AS agent_count"
                    " FROM workspaces.workspace_mobs wm"
                    " LEFT JOIN mobs.mob_members mm ON wm.mob_id = mm.mob_id"
                    " WHERE wm.workspace_id = :wid"
                    " GROUP BY wm.mob_id"
                ),
                {"wid": workspace_id},
            )
            all_have_agents = all(
                row["agent_count"] >= 2 for row in r.mappings()
            )
            checks["agents_complete"] = all_have_agents
            if all_have_agents:
                score += 25
            else:
                missing.append("Each MOB needs at least 2 agents")
        else:
            checks["agents_complete"] = False

        # ---------------------------------------------------------------
        # Check 3: Each agent has at least 1 skill bound (+25 points)
        # ---------------------------------------------------------------
        if mob_count > 0:
            r = await self.session.execute(
                text(
                    "SELECT DISTINCT mm.agent_id"
                    " FROM workspaces.workspace_mobs wm"
                    " JOIN mobs.mob_members mm ON wm.mob_id = mm.mob_id"
                    " WHERE wm.workspace_id = :wid"
                ),
                {"wid": workspace_id},
            )
            agent_ids = [str(row["agent_id"]) for row in r.mappings()]

            all_have_skills = True
            for aid in agent_ids:
                sr = await self.session.execute(
                    text(
                        "SELECT COUNT(*) FROM agents.agent_skill_bindings"
                        " WHERE agent_id = :aid"
                    ),
                    {"aid": aid},
                )
                if sr.scalar() == 0:
                    all_have_skills = False
                    break

            checks["skills_bound"] = all_have_skills
            if all_have_skills:
                score += 25
            else:
                missing.append("All agents need at least 1 skill bound")
        else:
            checks["skills_bound"] = False

        # ---------------------------------------------------------------
        # Check 4: All mandatory guardrails bound to all agents (+25 points)
        # ---------------------------------------------------------------
        mr = await self.session.execute(
            text("SELECT id, name FROM guardrails.guardrail_configs WHERE is_mandatory = TRUE"),
        )
        mandatory_guardrails = list(mr.mappings())

        if not mandatory_guardrails:
            # No mandatory guardrails defined — pass by default
            checks["guardrails_set"] = True
            score += 25
        elif mob_count > 0 and agent_ids:
            # Check each agent has ALL mandatory guardrails bound
            missing_bindings: list[str] = []
            for mg in mandatory_guardrails:
                gid = str(mg["id"])
                gname = mg["name"]
                for aid in agent_ids:
                    br = await self.session.execute(
                        text(
                            "SELECT 1 FROM guardrails.agent_guardrail_bindings"
                            " WHERE agent_id = :aid AND guardrail_id = :gid"
                        ),
                        {"aid": aid, "gid": gid},
                    )
                    if not br.scalar():
                        missing_bindings.append(f"Agent {aid} missing guardrail '{gname}'")

            checks["guardrails_set"] = len(missing_bindings) == 0
            if checks["guardrails_set"]:
                score += 25
            else:
                missing.extend(missing_bindings[:3])  # show first 3
                if len(missing_bindings) > 3:
                    missing.append(f"...and {len(missing_bindings) - 3} more")
        else:
            checks["guardrails_set"] = False
            missing.append("Mandatory guardrails exist but no agents to bind them to")

        return {
            "score": score,
            "checks": checks,
            "ready": score >= 75,
            "missing": missing,
        }
