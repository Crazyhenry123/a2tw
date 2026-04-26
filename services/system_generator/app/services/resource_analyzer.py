"""Fetch workspace resources from sibling services & DB to build context for the Expert Agent.

Exposes both the legacy ``build_workspace_context`` snapshot and a family of targeted
`list_*` / `get_*` helpers used by ``agent_tools`` so the Expert Agent can explore the
workspace dynamically (MOBs, agents, skills, MCPs, KBs, data sources, guardrails,
cedar policies, skill details).
"""

import asyncio
import json
import logging
from typing import Any

import httpx
import redis.asyncio as aioredis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings

logger = logging.getLogger(__name__)

CACHE_TTL = 300  # 5 minutes


async def _fetch(
    client: httpx.AsyncClient,
    url: str,
    user_id: str,
    params: dict | None = None,
) -> Any:
    """Fetch from a sibling service, return parsed JSON or empty dict on failure."""
    try:
        resp = await client.get(
            url, headers={"X-Dev-User-Id": user_id}, params=params, timeout=10.0
        )
        if resp.status_code == 200:
            return resp.json()
    except Exception as e:
        logger.warning("Failed to fetch %s: %s", url, e)
    return {}


async def build_workspace_context(
    workspace_id: str, user_id: str, redis_client: aioredis.Redis | None = None
) -> dict:
    """Build a structured context document for the Expert Agent.

    Fetches agents, MOBs, skills, guardrails, and AWS resources from sibling services.
    Results are cached in Redis for CACHE_TTL seconds.
    """
    cache_key = f"expert_ctx:{workspace_id}"

    # Check cache
    if redis_client:
        try:
            cached = await redis_client.get(cache_key)
            if cached:
                return json.loads(cached)
        except Exception:
            pass

    core = settings.core_domain_service_url
    cred = settings.credential_service_url
    guard = settings.guardrail_service_url

    async with httpx.AsyncClient() as client:
        # Fetch workspace first to get assigned mob_ids
        (workspace, guardrails_data, resources_data, models_data) = await asyncio.gather(
            _fetch(client, f"{core}/api/v1/workspaces/{workspace_id}", user_id),
            _fetch(client, f"{guard}/api/v1/guardrails", user_id),
            _fetch(client, f"{cred}/api/v1/resources", user_id, params={"workspace_id": workspace_id}),
            _fetch(client, f"{cred}/api/v1/resources/bedrock-models", user_id),
        )

        # Fetch only MOBs assigned to this workspace
        ws_mob_ids = workspace.get("mob_ids", []) if isinstance(workspace, dict) else []
        mobs = []
        agent_ids = set()
        for mid in ws_mob_ids[:20]:
            mob = await _fetch(client, f"{core}/api/v1/mobs/{mid}", user_id)
            if mob and mob.get("id"):
                mobs.append(mob)
                for member in mob.get("members", []):
                    agent_ids.add(member.get("agent_id"))

        # Fetch only agents that are members of workspace MOBs
        agents = []
        for aid in agent_ids:
            agent = await _fetch(client, f"{core}/api/v1/agents/{aid}", user_id)
            if agent and agent.get("id"):
                agents.append(agent)

        # Skills: only those bound to workspace agents (not global marketplace)
        skills = []
        seen_skills = set()
        for a in agents:
            for s in a.get("skills") or []:
                sid = s.get("skill_id") or s.get("id")
                if sid and sid not in seen_skills:
                    seen_skills.add(sid)
                    skills.append(s)

    guardrails = guardrails_data if isinstance(guardrails_data, list) else []
    resources = resources_data.get("resources", []) if isinstance(resources_data, dict) else []
    models = models_data.get("models", []) if isinstance(models_data, dict) else []

    # Fetch data sources bound to this workspace
    async with httpx.AsyncClient() as ds_client:
        ds_data = await _fetch(
            ds_client,
            f"{core}/api/v1/data-sources",
            user_id,
        )
    all_data_sources = ds_data.get("items", []) if isinstance(ds_data, dict) else []
    workspace_data_sources = [
        ds for ds in all_data_sources if workspace_id in (ds.get("workspace_ids") or [])
    ]

    context = {
        "workspace": {
            "id": workspace_id,
            "name": workspace.get("name", ""),
            "description": workspace.get("description", ""),
            "business_scenario": workspace.get("business_scenario", ""),
        },
        "agents": [
            {
                "id": a.get("id"),
                "name": a.get("name"),
                "role_type": a.get("role_type"),
                "model_id": a.get("model_id"),
                "description": a.get("description", ""),
                "system_prompt": (a.get("system_prompt") or "")[:300],
                "skills": [s.get("name", s.get("skill_id", "")) for s in (a.get("skills") or [])],
                "status": a.get("status"),
            }
            for a in agents
        ],
        "mobs": [
            {
                "id": m.get("id"),
                "name": m.get("name"),
                "topology_type": m.get("topology_type"),
                "target_task": m.get("target_task", ""),
                "member_count": len(m.get("members", [])),
                "instructions": m.get("instructions", ""),
                "status": m.get("status"),
            }
            for m in mobs
        ],
        "data_sources": [
            {
                "id": ds.get("id"),
                "name": ds.get("name"),
                "source_type": ds.get("source_type"),
                "description": ds.get("description", ""),
                "instructions": ds.get("instructions", ""),
                "status": ds.get("status"),
            }
            for ds in workspace_data_sources
        ],
        "bound_skills": [
            {
                "id": s.get("skill_id") or s.get("id"),
                "name": s.get("name", ""),
            }
            for s in skills
        ],
        "guardrails": [
            {
                "id": g.get("id"),
                "name": g.get("name"),
                "scope_type": g.get("scope_type"),
                "is_mandatory": g.get("is_mandatory", False),
            }
            for g in guardrails
        ],
        "aws_resources": [
            {
                "type": r.get("resource_type"),
                "name": r.get("name"),
                "region": r.get("region"),
            }
            for r in resources
        ],
        "available_models": [
            {
                "model_id": m.get("model_id"),
                "name": m.get("model_name"),
                "input_price_per_1k": m.get("input_price_per_1k"),
                "output_price_per_1k": m.get("output_price_per_1k"),
            }
            for m in models
        ],
    }

    # Cache
    if redis_client:
        try:
            await redis_client.setex(cache_key, CACHE_TTL, json.dumps(context))
        except Exception:
            pass

    return context


# ---------------------------------------------------------------------------
# Targeted DB-backed fetches (used by the Expert Agent's explore tools and by
# the pre-confirm scanner when validating a ProposalV2).
# ---------------------------------------------------------------------------


async def list_workspace_mcp_servers(
    session: AsyncSession, workspace_id: str
) -> list[dict]:
    """Return distinct MCP servers available to a workspace.

    Primary source: ``mobs.mob_mcp_servers`` joined to ``workspaces.workspace_mobs``.
    If a workspace-level binding table ever appears (e.g.
    ``workspaces.workspace_mcp_servers``) it is unioned in; missing tables are
    tolerated so callers aren't coupled to future migrations.
    """
    results: dict[str, dict] = {}
    try:
        rows = await session.execute(
            text(
                "SELECT DISTINCT mms.catalog_id AS id, mms.resource_name AS name,"
                " mms.mob_id AS mob_id"
                " FROM mobs.mob_mcp_servers mms"
                " JOIN workspaces.workspace_mobs wm ON wm.mob_id = mms.mob_id"
                " WHERE wm.workspace_id = :wid"
            ),
            {"wid": workspace_id},
        )
        for r in rows.mappings():
            key = str(r["id"])
            existing = results.setdefault(key, {
                "id": key,
                "name": r["name"],
                "source": "mob",
                "mob_ids": [],
            })
            existing["mob_ids"].append(str(r["mob_id"]))
    except Exception as e:
        logger.debug("mob_mcp_servers query failed: %s", e)
        try:
            await session.rollback()
        except Exception:
            pass

    # Optional workspace-level MCP binding table — tolerate absence
    try:
        rows = await session.execute(
            text(
                "SELECT catalog_id AS id, resource_name AS name"
                " FROM workspaces.workspace_mcp_servers"
                " WHERE workspace_id = :wid"
            ),
            {"wid": workspace_id},
        )
        for r in rows.mappings():
            key = str(r["id"])
            existing = results.setdefault(key, {"id": key, "name": r["name"], "source": "workspace", "mob_ids": []})
            if existing["source"] == "mob":
                existing["source"] = "both"
    except Exception:
        # Table does not exist yet — fine.
        try:
            await session.rollback()
        except Exception:
            pass

    return list(results.values())


async def list_workspace_knowledge_bases(
    session: AsyncSession, workspace_id: str
) -> list[dict]:
    """Return knowledge bases bound to the workspace."""
    try:
        rows = await session.execute(
            text(
                "SELECT knowledge_base_id AS id, created_at"
                " FROM workspaces.workspace_knowledge_bases"
                " WHERE workspace_id = :wid"
            ),
            {"wid": workspace_id},
        )
        return [{"id": str(r["id"]), "created_at": r["created_at"]} for r in rows.mappings()]
    except Exception as e:
        logger.debug("workspace_knowledge_bases query failed: %s", e)
        try:
            await session.rollback()
        except Exception:
            pass
        return []


async def list_workspace_data_sources(
    session: AsyncSession, workspace_id: str
) -> list[dict]:
    """Return data sources bound to the workspace with their full config."""
    try:
        rows = await session.execute(
            text(
                "SELECT ds.id, ds.name, ds.description, ds.source_type, ds.source_config,"
                " ds.discovered_resource_arn, ds.region, ds.status"
                " FROM data_sources.workspace_data_sources wds"
                " JOIN data_sources.data_sources ds ON ds.id = wds.data_source_id"
                " WHERE wds.workspace_id = :wid"
            ),
            {"wid": workspace_id},
        )
        out = []
        for r in rows.mappings():
            cfg = r["source_config"] if isinstance(r["source_config"], dict) else (
                json.loads(r["source_config"]) if r["source_config"] else {}
            )
            out.append({
                "id": str(r["id"]),
                "name": r["name"],
                "description": r["description"],
                "source_type": r["source_type"],
                "source_config": cfg,
                "resource_arn": r["discovered_resource_arn"],
                "region": r["region"],
                "status": r["status"],
            })
        return out
    except Exception as e:
        logger.debug("workspace_data_sources query failed: %s", e)
        try:
            await session.rollback()
        except Exception:
            pass
        return []


async def list_workspace_guardrails(
    session: AsyncSession, workspace_id: str, user_id: str | None = None
) -> list[dict]:
    """Return guardrails visible to a workspace owner, with full rule configs.

    Visibility rules match the Guardrail Service: the workspace owner's own
    guardrails + any organization-level guardrails (``owner_type='organization'``)
    + any mandatory guardrails. Returns the full ``rules`` JSONB including
    policy types (not just IDs).
    """
    try:
        owner_id = user_id
        if owner_id is None:
            row = await session.execute(
                text("SELECT user_id FROM workspaces.workspaces WHERE id = :wid"),
                {"wid": workspace_id},
            )
            r = row.mappings().first()
            owner_id = str(r["user_id"]) if r and r.get("user_id") else None

        params: dict = {"owner": owner_id}
        where = ["(owner_type = 'organization' OR is_mandatory = TRUE"]
        if owner_id:
            where[-1] += " OR owner_id = :owner"
        where[-1] += ")"

        rows = await session.execute(
            text(
                "SELECT id, owner_id, owner_type::text AS owner_type,"
                " scope_type::text AS scope_type, name, rules, is_mandatory"
                " FROM guardrails.guardrail_configs WHERE " + " AND ".join(where)
            ),
            params,
        )
        out = []
        for r in rows.mappings():
            rules = r["rules"] if isinstance(r["rules"], dict) else (
                json.loads(r["rules"]) if r["rules"] else {}
            )
            out.append({
                "id": str(r["id"]),
                "name": r["name"],
                "owner_type": r["owner_type"],
                "scope_type": r["scope_type"],
                "is_mandatory": bool(r["is_mandatory"]),
                "rules": rules,
                "policy_types": sorted(rules.keys()) if isinstance(rules, dict) else [],
            })
        return out
    except Exception as e:
        logger.debug("workspace_guardrails query failed: %s", e)
        try:
            await session.rollback()
        except Exception:
            pass
        return []


async def list_cedar_policies(
    session: AsyncSession, workspace_id: str
) -> list[dict]:
    """Return cedar policies applying to a workspace across scopes.

    Includes scopes:
      - ``organization`` (always applies)
      - ``department`` (best-effort: matches workspace owner's department)
      - ``workspace`` where scope_id == workspace_id
      - ``mob`` for any mob in the workspace
      - ``agent`` for any agent in a mob in the workspace
    """
    try:
        # Find department, mob_ids, agent_ids for this workspace
        dept_row = await session.execute(
            text(
                "SELECT u.department"
                " FROM workspaces.workspaces w"
                " JOIN identity.users u ON u.id = w.user_id"
                " WHERE w.id = :wid"
            ),
            {"wid": workspace_id},
        )
        dept = None
        r = dept_row.mappings().first()
        if r:
            dept = r.get("department")

        mob_rows = await session.execute(
            text("SELECT mob_id FROM workspaces.workspace_mobs WHERE workspace_id = :wid"),
            {"wid": workspace_id},
        )
        mob_ids = [str(r["mob_id"]) for r in mob_rows.mappings()]

        agent_ids: list[str] = []
        if mob_ids:
            agent_rows = await session.execute(
                text(
                    "SELECT DISTINCT agent_id FROM mobs.mob_members"
                    " WHERE mob_id = ANY(CAST(:mids AS uuid[]))"
                ),
                {"mids": mob_ids},
            )
            agent_ids = [str(r["agent_id"]) for r in agent_rows.mappings()]

        params = {
            "wid": workspace_id,
            "mob_ids": mob_ids or None,
            "agent_ids": agent_ids or None,
            "dept": dept,
        }
        clauses = ["(scope_level = 'organization')"]
        if dept:
            clauses.append("(scope_level = 'department' AND scope_id::text = :dept)")
        clauses.append("(scope_level = 'workspace' AND scope_id = :wid)")
        if mob_ids:
            clauses.append("(scope_level = 'mob' AND scope_id = ANY(CAST(:mob_ids AS uuid[])))")
        if agent_ids:
            clauses.append("(scope_level = 'agent' AND scope_id = ANY(CAST(:agent_ids AS uuid[])))")

        rows = await session.execute(
            text(
                "SELECT id, guardrail_id, cedar_text, scope_level, scope_id,"
                " version, status, policy_store_id, agentcore_policy_id"
                " FROM harness.cedar_policies"
                " WHERE status = 'active' AND (" + " OR ".join(clauses) + ")"
            ),
            params,
        )
        return [
            {
                "id": str(r["id"]),
                "guardrail_id": str(r["guardrail_id"]) if r["guardrail_id"] else None,
                "scope_level": r["scope_level"],
                "scope_id": str(r["scope_id"]) if r["scope_id"] else None,
                "version": r["version"],
                "status": r["status"],
                "cedar_text": r["cedar_text"],
                "policy_store_id": r["policy_store_id"],
                "agentcore_policy_id": r["agentcore_policy_id"],
            }
            for r in rows.mappings()
        ]
    except Exception as e:
        logger.debug("cedar_policies query failed: %s", e)
        return []


async def get_skill_detail(session: AsyncSession, skill_id: str) -> dict | None:
    """Return SKILL.md content + code artifact S3 key for the current version.

    Reads ``skills.skill_versions.definition`` JSONB which carries
    ``code_artifact_s3_key``, ``prompt_template`` (SKILL.md content), and
    ``api_config`` per the schema comments.
    """
    try:
        rows = await session.execute(
            text(
                "SELECT s.id, s.name, s.description, s.category, s.skill_type::text AS skill_type,"
                " s.status::text AS status, sv.version_number, sv.definition, sv.input_schema,"
                " sv.output_schema"
                " FROM skills.skills s"
                " JOIN skills.skill_versions sv ON sv.id = s.current_version_id"
                " WHERE s.id = :sid"
            ),
            {"sid": skill_id},
        )
        r = rows.mappings().first()
        if not r:
            return None
        definition = r["definition"] if isinstance(r["definition"], dict) else (
            json.loads(r["definition"]) if r["definition"] else {}
        )
        return {
            "id": str(r["id"]),
            "name": r["name"],
            "description": r["description"],
            "category": r["category"],
            "skill_type": r["skill_type"],
            "status": r["status"],
            "version_number": r["version_number"],
            "skill_md": definition.get("prompt_template") or definition.get("skill_md") or "",
            "code_artifact_s3_key": definition.get("code_artifact_s3_key"),
            "api_config": definition.get("api_config"),
            "input_schema": r["input_schema"],
            "output_schema": r["output_schema"],
        }
    except Exception as e:
        logger.debug("get_skill_detail(%s) failed: %s", skill_id, e)
        return None
