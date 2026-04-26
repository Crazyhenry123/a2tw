"""Pre-confirm scanner for ProposalV2.

Walks a ProposalV2 payload and checks it against the current workspace context
(bound skills, MCPs, KBs, data sources, guardrails, allowed models, budget) to
surface risks BEFORE the proposal is confirmed and handed off to the packaging
phase.

Finding severities:
    critical — blocks confirm unless ``?force=true`` is supplied
    warn     — surfaces in UI; does not block
    info     — purely informational

Current checks:
    * UNRESOLVED_SKILL      — agent skill ID not in workspace bound skills
    * UNRESOLVED_MCP        — agent MCP ID not in workspace MCPs
    * UNRESOLVED_RESOURCE   — agent KB / data source not bound to workspace
    * INVALID_ENTRY         — topology.entry_agent missing from agents[]
    * MISSING_GUARDRAIL     — agent lacks a mandatory workspace guardrail
    * COST_OVER_BUDGET      — resource_estimate.monthly_cost > workspace budget
    * MODEL_NOT_ALLOWED     — model_id not in workspace allowed models
    * SKILL_OVERLOAD        — agent has >15 skills bound
"""

from __future__ import annotations

import logging
from typing import Any, Iterable

from sqlalchemy.exc import SQLAlchemyError

from app.schemas.proposals import ProposalV2, ScanFinding

logger = logging.getLogger(__name__)


SKILL_OVERLOAD_THRESHOLD = 15


def _ids(items: Iterable[dict] | None, *keys: str) -> set[str]:
    """Collect UUID-ish identifiers from a list of dicts under multiple possible keys."""
    out: set[str] = set()
    for item in items or []:
        if not isinstance(item, dict):
            continue
        for k in keys:
            val = item.get(k)
            if val:
                out.add(str(val))
                break
    return out


def _workspace_bound_sets(workspace_ctx: dict) -> dict[str, set[str]]:
    """Extract ID sets from a workspace_ctx dict.

    Expected shape (any of these keys may be missing — tolerate gracefully):
        {
          "bound_skills":   [{"id": ...}, ...],
          "mcp_servers":    [{"id": ...}, ...],
          "knowledge_bases":[{"id": ...}, ...],
          "data_sources":   [{"id": ...}, ...],
          "guardrails":     [{"id": ..., "is_mandatory": bool}, ...],
          "allowed_models": ["model_id", ...] or [{"model_id": ...}, ...],
          "monthly_budget_usd": float | None,
        }
    """
    skills = _ids(workspace_ctx.get("bound_skills"), "id", "skill_id")
    mcps = _ids(workspace_ctx.get("mcp_servers"), "id", "catalog_id")
    kbs = _ids(workspace_ctx.get("knowledge_bases"), "id", "knowledge_base_id")
    dss = _ids(workspace_ctx.get("data_sources"), "id", "data_source_id")

    guardrail_ids: set[str] = set()
    mandatory_ids: set[str] = set()
    for g in workspace_ctx.get("guardrails") or []:
        if not isinstance(g, dict):
            continue
        gid = g.get("id")
        if gid:
            guardrail_ids.add(str(gid))
            if g.get("is_mandatory"):
                mandatory_ids.add(str(gid))

    allowed_models: set[str] = set()
    for m in workspace_ctx.get("allowed_models") or workspace_ctx.get("available_models") or []:
        if isinstance(m, str):
            allowed_models.add(m)
        elif isinstance(m, dict) and m.get("model_id"):
            allowed_models.add(m["model_id"])

    return {
        "skills": skills,
        "mcps": mcps,
        "knowledge_bases": kbs,
        "data_sources": dss,
        "guardrails": guardrail_ids,
        "mandatory_guardrails": mandatory_ids,
        "allowed_models": allowed_models,
    }


async def scan(proposal: ProposalV2, workspace_ctx: dict) -> list[ScanFinding]:
    """Run every check against a ProposalV2. Pure — safe to call anywhere."""
    findings: list[ScanFinding] = []
    bound = _workspace_bound_sets(workspace_ctx or {})
    agent_names = {a.name for a in proposal.agents}

    # --- Topology sanity -------------------------------------------------
    if proposal.topology.entry_agent not in agent_names:
        findings.append(ScanFinding(
            severity="critical",
            code="INVALID_ENTRY",
            message=(
                f"topology.entry_agent '{proposal.topology.entry_agent}' is not"
                f" one of the agent names [{', '.join(sorted(agent_names)) or '<empty>'}]"
            ),
            path="topology.entry_agent",
        ))

    # --- Budget ----------------------------------------------------------
    budget = workspace_ctx.get("monthly_budget_usd")
    if budget is not None:
        est = float(
            proposal.resource_estimate.get("monthly_cost_usd")
            or proposal.resource_estimate.get("monthly_cost")
            or 0
        )
        if est and est > float(budget):
            findings.append(ScanFinding(
                severity="warn",
                code="COST_OVER_BUDGET",
                message=(
                    f"resource_estimate.monthly_cost_usd={est:.2f} exceeds"
                    f" workspace budget {float(budget):.2f}"
                ),
                path="resource_estimate.monthly_cost_usd",
            ))

    # --- Per-agent checks ------------------------------------------------
    # Short-circuit resource checks if the workspace context is entirely empty
    # (tests may pass workspace_ctx={}); only enforce what we can observe.
    have_ws_info = any(bound[k] for k in ("skills", "mcps", "knowledge_bases", "data_sources", "guardrails"))

    for idx, agent in enumerate(proposal.agents):
        base = f"agents[{idx}]"

        # UNRESOLVED_SKILL
        if bound["skills"] or have_ws_info:
            for skill_id in agent.skills:
                if skill_id not in bound["skills"]:
                    findings.append(ScanFinding(
                        severity="critical",
                        code="UNRESOLVED_SKILL",
                        message=(
                            f"Agent '{agent.name}' binds skill '{skill_id}' which is"
                            " not bound to any workspace agent."
                        ),
                        path=f"{base}.skills",
                    ))

        # UNRESOLVED_MCP
        if bound["mcps"] or have_ws_info:
            for mcp_id in agent.mcp_servers:
                if mcp_id not in bound["mcps"]:
                    findings.append(ScanFinding(
                        severity="critical",
                        code="UNRESOLVED_MCP",
                        message=(
                            f"Agent '{agent.name}' binds MCP '{mcp_id}' which is"
                            " not available to this workspace."
                        ),
                        path=f"{base}.mcp_servers",
                    ))

        # UNRESOLVED_RESOURCE (KB or data source)
        if bound["knowledge_bases"] or have_ws_info:
            for kb_id in agent.knowledge_bases:
                if kb_id not in bound["knowledge_bases"]:
                    findings.append(ScanFinding(
                        severity="critical",
                        code="UNRESOLVED_RESOURCE",
                        message=(
                            f"Agent '{agent.name}' binds knowledge base '{kb_id}'"
                            " which is not bound to this workspace."
                        ),
                        path=f"{base}.knowledge_bases",
                    ))

        if bound["data_sources"] or have_ws_info:
            for ds_id in agent.data_sources:
                if ds_id not in bound["data_sources"]:
                    findings.append(ScanFinding(
                        severity="critical",
                        code="UNRESOLVED_RESOURCE",
                        message=(
                            f"Agent '{agent.name}' binds data source '{ds_id}'"
                            " which is not bound to this workspace."
                        ),
                        path=f"{base}.data_sources",
                    ))

        # MISSING_GUARDRAIL (warn when workspace has mandatory ones)
        if bound["mandatory_guardrails"]:
            agent_guardrails = set(agent.guardrails)
            missing = bound["mandatory_guardrails"] - agent_guardrails
            if missing:
                findings.append(ScanFinding(
                    severity="warn",
                    code="MISSING_GUARDRAIL",
                    message=(
                        f"Agent '{agent.name}' is missing mandatory workspace"
                        f" guardrail(s): {sorted(missing)}"
                    ),
                    path=f"{base}.guardrails",
                ))

        # MODEL_NOT_ALLOWED
        if bound["allowed_models"] and agent.model_id not in bound["allowed_models"]:
            findings.append(ScanFinding(
                severity="warn",
                code="MODEL_NOT_ALLOWED",
                message=(
                    f"Agent '{agent.name}' model_id='{agent.model_id}' is not in"
                    " the workspace allowed_models list."
                ),
                path=f"{base}.model_id",
            ))

        # SKILL_OVERLOAD
        if len(agent.skills) > SKILL_OVERLOAD_THRESHOLD:
            findings.append(ScanFinding(
                severity="info",
                code="SKILL_OVERLOAD",
                message=(
                    f"Agent '{agent.name}' has {len(agent.skills)} skills bound"
                    f" (>{SKILL_OVERLOAD_THRESHOLD}); context window may suffer."
                ),
                path=f"{base}.skills",
            ))

    # --- Runtime role check ---------------------------------------------
    # If the proposal names a runtime_role_arn, confirm it's in the
    # workspace's registered runtime roles. Missing registration is a warn
    # (the user might have entered an ARN without registering it yet); a
    # bad-looking ARN string is critical.
    role_arn = (proposal.runtime_config.runtime_role_arn or "").strip()
    if role_arn:
        if not role_arn.startswith("arn:aws:iam::") or ":role/" not in role_arn:
            findings.append(ScanFinding(
                severity="critical",
                code="INVALID_RUNTIME_ROLE",
                message=(
                    f"runtime_config.runtime_role_arn='{role_arn}' is not a"
                    " valid IAM role ARN (expected arn:aws:iam::<acct>:role/<name>)."
                ),
                path="runtime_config.runtime_role_arn",
            ))
        else:
            registered = set((workspace_ctx or {}).get("runtime_role_arns") or [])
            if registered and role_arn not in registered:
                findings.append(ScanFinding(
                    severity="warn",
                    code="RUNTIME_ROLE_UNRESOLVED",
                    message=(
                        f"runtime_config.runtime_role_arn='{role_arn}' is not in"
                        " this workspace's registered runtime roles; register it"
                        " via Credentials → Runtime Roles before deploying."
                    ),
                    path="runtime_config.runtime_role_arn",
                ))

    return findings


def has_critical(findings: Iterable[ScanFinding]) -> bool:
    return any(f.severity == "critical" for f in findings)


async def load_workspace_ctx_from_db(session, workspace_id: str, user_id: str | None = None) -> dict:
    """Assemble a scanner-shaped workspace_ctx from the DB.

    Delegates to ``resource_analyzer`` helpers so any new fetches automatically
    feed the scanner.
    """
    from app.services import resource_analyzer

    guardrails = await resource_analyzer.list_workspace_guardrails(session, workspace_id, user_id)
    mcps = await resource_analyzer.list_workspace_mcp_servers(session, workspace_id)
    kbs = await resource_analyzer.list_workspace_knowledge_bases(session, workspace_id)
    dss = await resource_analyzer.list_workspace_data_sources(session, workspace_id)

    # Skills: whatever is bound via agents in this workspace's MOBs.
    # `agent_skill_bindings.skill_id` is VARCHAR (migration 011) — it can be a
    # UUID pointing at skills.skills OR a string identifier from
    # governance.authorized_resources. The Expert Agent emits names in
    # proposals, so accept id, name, and authorized_resources.resource_name
    # as interchangeable identifiers.
    try:
        from sqlalchemy import text as _t
        rows = await session.execute(_t(
            "SELECT DISTINCT ask.skill_id AS id,"
            "   COALESCE(s.name, ar.resource_name) AS name"
            " FROM agents.agent_skill_bindings ask"
            " JOIN mobs.mob_members mm ON mm.agent_id = ask.agent_id"
            " JOIN workspaces.workspace_mobs wm ON wm.mob_id = mm.mob_id"
            " LEFT JOIN skills.skills s ON s.id::text = ask.skill_id"
            " LEFT JOIN governance.authorized_resources ar"
            "   ON ar.resource_type = 'skill' AND ar.resource_id = ask.skill_id"
            " WHERE wm.workspace_id = :wid"
        ), {"wid": workspace_id})
        skills = []
        for r in rows.mappings():
            skills.append({"id": str(r["id"])})
            name = r.get("name")
            if name:
                skills.append({"id": str(name)})
    except SQLAlchemyError as e:
        # DB-specific failures (missing table, permission, etc.) are soft-fail:
        # the scanner still returns partial workspace context so the UI can
        # render the proposal editor. Transport errors (timeout, connection
        # refused) propagate so the caller sees them as 5xx.
        logger.warning("workspace skill fetch for scanner failed: %s", e)
        try:
            await session.rollback()
        except Exception:
            pass
        skills = []

    # Registered runtime role ARNs for this workspace (layer 2/3).
    runtime_role_arns: list[str] = []
    try:
        from sqlalchemy import text as _t
        rows = await session.execute(_t(
            "SELECT arn FROM credentials.runtime_roles WHERE workspace_id = :wid"
        ), {"wid": workspace_id})
        runtime_role_arns = [str(r["arn"]) for r in rows.mappings()]
    except SQLAlchemyError as e:
        logger.debug("runtime_roles fetch failed: %s", e)
        try:
            await session.rollback()
        except Exception:
            pass

    return {
        "bound_skills": skills,
        "mcp_servers": mcps,
        "knowledge_bases": kbs,
        "data_sources": dss,
        "guardrails": guardrails,
        "runtime_role_arns": runtime_role_arns,
    }
