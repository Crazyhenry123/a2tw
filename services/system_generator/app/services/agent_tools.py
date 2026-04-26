"""Custom tools for the Expert Agent.

These tools allow the Expert Agent to actively query platform resources
during conversation, supplementing the static context snapshot.

Tools split into two families:

* **HTTP tools** (``scan_workspace_resources``, ``list_available_*``,
  ``estimate_system_cost``) — call sibling services via httpx.
* **DB-sourced tools** (``list_workspace_mcp_servers``,
  ``list_workspace_knowledge_bases``, ``list_workspace_data_sources``,
  ``list_workspace_guardrails``, ``list_cedar_policies``,
  ``get_skill_detail``) — query Postgres directly via the
  ``resource_analyzer`` async helpers. Because Strands calls tools
  synchronously, these wrap a short-lived asyncio event loop via ``_run``.
"""

import asyncio
import functools
import json
import logging
from typing import Awaitable, Callable, TypeVar

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from strands import tool

from app.config import settings
from app.services import resource_analyzer

logger = logging.getLogger(__name__)

T = TypeVar("T")

# Module-level state set by the engine before each turn
_current_user_id: str = ""
_current_workspace_id: str = ""
_current_agent_id: str = ""
_current_session_id: str = ""


def set_tool_context(
    user_id: str,
    workspace_id: str,
    agent_id: str = "",
    session_id: str = "",
    session_factory: async_sessionmaker | None = None,
):
    """Set the user/workspace context for tool calls in the current turn.

    ``session_factory`` is accepted for call-site compatibility with the
    engine but ignored — DB-sourced tools build a per-call engine inside
    their own event loop (see ``_run`` for why a shared factory can't
    cross event loops).
    """
    global _current_user_id, _current_workspace_id, _current_agent_id, _current_session_id
    _current_user_id = user_id
    _current_workspace_id = workspace_id
    _current_agent_id = agent_id
    _current_session_id = session_id
    # session_factory deliberately unused — see _run docstring.
    del session_factory


def _headers() -> dict:
    return {"X-Dev-User-Id": _current_user_id, "Content-Type": "application/json"}


def _run(coro_factory: Callable[[AsyncSession], Awaitable[T]]) -> T:
    """Execute an async analyzer call against a short-lived AsyncSession.

    Strands calls tool functions synchronously so we spin up a one-shot
    event loop per call. An asyncpg engine CANNOT be shared across loops —
    its connections carry Futures bound to the loop they were born in,
    and reusing them in a fresh loop raises ``got Future attached to a
    different loop`` (the FastAPI request loop vs our per-tool loop).

    Therefore we build the engine *inside* the new loop, and dispose it
    before the loop closes. The cost is one extra TCP connect per tool
    call (Expert Agent workspace scans are already slow, so this is in
    the noise). If latency becomes a problem we can thread the engine
    from set_tool_context — but that engine would need to live on a
    single loop that the Strands sync path drives synchronously, which
    it can't today.
    """

    async def _inner() -> T:
        engine = create_async_engine(settings.pg_dsn, pool_pre_ping=True)
        try:
            factory = async_sessionmaker(
                bind=engine, class_=AsyncSession, expire_on_commit=False,
            )
            async with factory() as session:
                return await coro_factory(session)
        finally:
            await engine.dispose()

    try:
        loop = asyncio.new_event_loop()
        try:
            return loop.run_until_complete(_inner())
        finally:
            loop.close()
    except RuntimeError:
        # Fallback: if we're already inside a running loop (shouldn't happen
        # in the Strands sync code path, but covers tests that use anyio).
        return asyncio.run(_inner())


def _policy_gate_check_sync(tool_name: str, tool_args: dict | None = None) -> tuple[bool, str]:
    """Call the policy gate synchronously. Returns (allow, reason).

    Fails open on any error so Expert Agent resource-enumeration tools remain
    functional when the guardrail service is unreachable. Denials are always
    logged to harness.tool_call_decisions by the policy gate itself.
    """
    if not _current_agent_id:
        # Expert Agent doesn't have a bound agent_id context — skip.
        return True, ""
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.post(
                f"{settings.guardrail_service_url}/api/v1/guardrails/policy-gate/evaluate",
                json={
                    "agent_id": _current_agent_id,
                    "session_id": _current_session_id or None,
                    "mob_id": None,
                    "tool_name": tool_name,
                    "tool_args": tool_args or {},
                },
                headers={
                    "X-Dev-User-Id": _current_user_id
                    or "00000000-0000-0000-0000-000000000100",
                },
            )
            if resp.status_code == 200:
                data = resp.json()
                decision = data.get("decision", "ALLOW")
                reason = data.get("reason") or ""
                return decision == "ALLOW", reason
            logger.warning(
                "Policy gate returned %d for tool=%s: %s",
                resp.status_code, tool_name, resp.text[:200],
            )
    except Exception:
        logger.warning("Policy gate sync call failed (fail-open) for %s", tool_name, exc_info=True)
    return True, ""


def _policy_checked(tool_name: str):
    """Decorator: run the policy gate before invoking a Strands @tool function."""
    def outer(fn):
        @functools.wraps(fn)
        def inner(*args, **kwargs):
            allow, reason = _policy_gate_check_sync(tool_name, kwargs or None)
            if not allow:
                return f"Tool '{tool_name}' blocked by policy gate: {reason or 'denied'}"
            return fn(*args, **kwargs)
        return inner
    return outer


@tool
@_policy_checked("scan_workspace_resources")
def scan_workspace_resources() -> str:
    """Scan and list all resources assigned to the current workspace — MOBs, their member agents, bound skills, and discovered AWS resources."""
    try:
        with httpx.Client(timeout=10.0) as client:
            core = settings.core_domain_service_url
            cred = settings.credential_service_url
            h = _headers()

            # 1. Get workspace to find assigned MOB IDs
            ws = client.get(f"{core}/api/v1/workspaces/{_current_workspace_id}", headers=h).json()
            ws_mob_ids = ws.get("mob_ids", [])

            # 2. Fetch only MOBs assigned to this workspace
            mobs = []
            agent_ids = set()
            for mid in ws_mob_ids[:20]:
                mob = client.get(f"{core}/api/v1/mobs/{mid}", headers=h).json()
                if mob.get("id"):
                    mobs.append(mob)
                    for member in mob.get("members", []):
                        agent_ids.add(member.get("agent_id"))

            # 3. Fetch only agents that are members of workspace MOBs
            agents = []
            for aid in agent_ids:
                agent = client.get(f"{core}/api/v1/agents/{aid}", headers=h).json()
                if agent.get("id"):
                    agents.append(agent)

            # 4. Collect skills from agent bindings (no global marketplace dump)
            skill_names = set()
            for a in agents:
                for s in a.get("skills") or []:
                    skill_names.add(s.get("name", s.get("skill_id", "?")))

            # 4b. Collect tools from agent bindings
            tool_names = set()
            for a in agents:
                for t in a.get("tools") or []:
                    tool_names.add(t.get("name", t.get("tool_id", "?")))

            # 5. AWS resources (scoped to workspace)
            resources = client.get(
                f"{cred}/api/v1/resources",
                params={"workspace_id": _current_workspace_id},
                headers=h,
            ).json()

            summary = []
            summary.append(f"**Workspace: {ws.get('name', _current_workspace_id)}**\n")

            summary.append(f"**Agents in workspace ({len(agents)}):**")
            for a in agents:
                skills = ", ".join(s.get("name", "?") for s in (a.get("skills") or [])) or "none"
                summary.append(f"  - {a['name']} ({a.get('role_type', 'custom')}, model: {a.get('model_id', 'N/A')}, skills: [{skills}])")

            summary.append(f"\n**MOBs in workspace ({len(mobs)}):**")
            for m in mobs:
                members = ", ".join(mem.get("role_in_mob", "agent") for mem in (m.get("members") or []))
                summary.append(f"  - {m['name']} (topology: {m.get('topology_type', 'N/A')}, members: [{members}])")

            summary.append(f"\n**Skills bound to agents ({len(skill_names)}):**")
            for sn in sorted(skill_names):
                summary.append(f"  - {sn}")

            summary.append(f"\n**Tools bound to agents ({len(tool_names)}):**")
            for tn in sorted(tool_names):
                summary.append(f"  - {tn}")

            # 6. Data sources (scoped to workspace)
            ds_resp = client.get(f"{core}/api/v1/data-sources", headers=h).json()
            all_ds = ds_resp.get("items", []) if isinstance(ds_resp, dict) else []
            ws_ds = [ds for ds in all_ds if _current_workspace_id in (ds.get("workspace_ids") or [])]

            aws_res = resources.get("resources", [])
            summary.append(f"\n**AWS Resources ({len(aws_res)}):**")
            for r in aws_res:
                summary.append(f"  - [{r.get('resource_type')}] {r.get('name')} ({r.get('region')})")

            summary.append(f"\n**Data Sources ({len(ws_ds)}):**")
            for ds in ws_ds:
                instr = f" | instructions: {ds.get('instructions', '')}" if ds.get("instructions") else ""
                summary.append(f"  - {ds['name']} (type: {ds.get('source_type', 'N/A')}, status: {ds.get('status', 'N/A')}{instr})")

            return "\n".join(summary)
    except Exception as e:
        return f"Error scanning resources: {e}"


@tool
@_policy_checked("list_available_agents")
def list_available_agents() -> str:
    """List AI agents that are members of MOBs assigned to this workspace."""
    try:
        with httpx.Client(timeout=10.0) as client:
            core = settings.core_domain_service_url
            h = _headers()

            # Get workspace MOBs -> member agent IDs
            ws = client.get(f"{core}/api/v1/workspaces/{_current_workspace_id}", headers=h).json()
            agent_ids = set()
            for mid in ws.get("mob_ids", []):
                mob = client.get(f"{core}/api/v1/mobs/{mid}", headers=h).json()
                for member in mob.get("members", []):
                    agent_ids.add(member.get("agent_id"))

            if not agent_ids:
                return "No agents in this workspace's MOBs yet."

            lines = []
            for aid in agent_ids:
                a = client.get(f"{core}/api/v1/agents/{aid}", headers=h).json()
                if not a.get("id"):
                    continue
                skills = ", ".join(s.get("name", "?") for s in (a.get("skills") or [])) or "none"
                prompt_preview = (a.get("system_prompt") or "")[:200]
                prompt_part = f"\n  system_prompt: {prompt_preview}..." if prompt_preview else ""
                lines.append(
                    f"- **{a['name']}** | role: {a.get('role_type')} | model: {a.get('model_id')} | "
                    f"skills: [{skills}] | status: {a.get('status')}{prompt_part}"
                )
            return "\n".join(lines) if lines else "No agents in this workspace's MOBs yet."
    except Exception as e:
        return f"Error listing agents: {e}"


@tool
@_policy_checked("list_available_mobs")
def list_available_mobs() -> str:
    """List MOB teams assigned to this workspace with their topology, members, and status."""
    try:
        with httpx.Client(timeout=10.0) as client:
            core = settings.core_domain_service_url
            h = _headers()

            # Get workspace -> mob_ids -> fetch each MOB
            ws = client.get(f"{core}/api/v1/workspaces/{_current_workspace_id}", headers=h).json()
            ws_mob_ids = ws.get("mob_ids", [])
            if not ws_mob_ids:
                return "No MOBs assigned to this workspace yet."

            mobs = []
            for mid in ws_mob_ids:
                mob = client.get(f"{core}/api/v1/mobs/{mid}", headers=h).json()
                if mob.get("id"):
                    mobs.append(mob)

            if not mobs:
                return "No MOBs assigned to this workspace yet."

            lines = []
            for m in mobs:
                members = ", ".join(
                    mem.get("role_in_mob", "?") for mem in (m.get("members") or [])
                ) or "no members"
                instr = m.get("instructions", "")
                instr_part = f"\n  instructions: {instr}" if instr else ""
                lines.append(
                    f"- **{m['name']}** | topology: {m.get('topology_type')} | "
                    f"task: {m.get('target_task', 'N/A')} | members: [{members}] | status: {m.get('status')}{instr_part}"
                )
            return "\n".join(lines)
    except Exception as e:
        return f"Error listing MOBs: {e}"


@tool
@_policy_checked("list_available_skills")
def list_available_skills() -> str:
    """List skills currently bound to agents in this workspace, plus the skill marketplace for new assignments."""
    try:
        with httpx.Client(timeout=10.0) as client:
            core = settings.core_domain_service_url
            h = _headers()

            # Get workspace agents and their bound skills
            ws = client.get(f"{core}/api/v1/workspaces/{_current_workspace_id}", headers=h).json()
            bound_skills = []
            agent_ids = set()
            for mid in ws.get("mob_ids", []):
                mob = client.get(f"{core}/api/v1/mobs/{mid}", headers=h).json()
                for member in mob.get("members", []):
                    agent_ids.add(member.get("agent_id"))
            for aid in agent_ids:
                agent = client.get(f"{core}/api/v1/agents/{aid}", headers=h).json()
                for s in agent.get("skills") or []:
                    bound_skills.append(f"{s.get('name', '?')} (on {agent.get('name', '?')})")

            lines = []
            if bound_skills:
                lines.append("**Skills bound to workspace agents:**")
                for bs in bound_skills:
                    lines.append(f"  - {bs}")
            else:
                lines.append("**No skills bound to workspace agents yet.**")
                lines.append("\nTo add skills, assign them to agents that are members of MOBs in this workspace.")

            return "\n".join(lines)
    except Exception as e:
        return f"Error listing skills: {e}"


@tool
@_policy_checked("list_available_tools")
def list_available_tools() -> str:
    """List tools currently bound to agents in this workspace, plus the tool marketplace for new assignments."""
    try:
        with httpx.Client(timeout=10.0) as client:
            core = settings.core_domain_service_url
            h = _headers()

            # Get workspace agents and their bound tools
            ws = client.get(f"{core}/api/v1/workspaces/{_current_workspace_id}", headers=h).json()
            bound_tools = []
            agent_ids = set()
            for mid in ws.get("mob_ids", []):
                mob = client.get(f"{core}/api/v1/mobs/{mid}", headers=h).json()
                for member in mob.get("members", []):
                    agent_ids.add(member.get("agent_id"))
            for aid in agent_ids:
                agent = client.get(f"{core}/api/v1/agents/{aid}", headers=h).json()
                for t in agent.get("tools") or []:
                    bound_tools.append(f"{t.get('name', '?')} (on {agent.get('name', '?')})")

            lines = []
            if bound_tools:
                lines.append("**Tools bound to workspace agents:**")
                for bt in bound_tools:
                    lines.append(f"  - {bt}")
            else:
                lines.append("**No tools bound to workspace agents yet.**")
                lines.append("\nTo add tools, assign them to agents that are members of MOBs in this workspace.")

            return "\n".join(lines)
    except Exception as e:
        return f"Error listing tools: {e}"


@tool
@_policy_checked("list_workspace_data_sources")
def list_workspace_data_sources() -> str:
    """List data sources bound to this workspace with their type, description, and usage instructions."""
    try:
        with httpx.Client(timeout=10.0) as client:
            core = settings.core_domain_service_url
            h = _headers()

            ds_resp = client.get(f"{core}/api/v1/data-sources", headers=h).json()
            all_ds = ds_resp.get("items", []) if isinstance(ds_resp, dict) else []
            ws_ds = [ds for ds in all_ds if _current_workspace_id in (ds.get("workspace_ids") or [])]

            if not ws_ds:
                return "No data sources bound to this workspace yet."

            lines = []
            for ds in ws_ds:
                instr = ds.get("instructions", "")
                instr_part = f"\n  instructions: {instr}" if instr else ""
                lines.append(
                    f"- **{ds['name']}** | type: {ds.get('source_type')} | "
                    f"description: {ds.get('description', 'N/A')} | status: {ds.get('status')}{instr_part}"
                )
            return "\n".join(lines)
    except Exception as e:
        return f"Error listing data sources: {e}"


@tool
@_policy_checked("estimate_system_cost")
def estimate_system_cost(system_type: str, num_agents: int, model_id: str, daily_tasks: int) -> str:
    """Estimate monthly cost for a proposed multi-agent system.

    Args:
        system_type: Type of system (multi_agent, workflow, hybrid)
        num_agents: Number of agents in the system
        model_id: Primary model ID (e.g. anthropic.claude-sonnet-4-6-v1)
        daily_tasks: Estimated number of tasks per day
    """
    # Pricing per 1K tokens
    pricing = {
        "anthropic.claude-opus-4-6-v1": {"input": 0.015, "output": 0.075},
        "anthropic.claude-sonnet-4-6-v1": {"input": 0.003, "output": 0.015},
        "anthropic.claude-haiku-4-5-20251001": {"input": 0.0008, "output": 0.004},
    }

    model_price = pricing.get(model_id, pricing["anthropic.claude-sonnet-4-6-v1"])

    # Estimate tokens per task based on system type
    tokens_per_task = {
        "multi_agent": 8000 * num_agents,
        "workflow": 5000 * num_agents,
        "hybrid": 6500 * num_agents,
    }.get(system_type, 6000 * num_agents)

    input_tokens = tokens_per_task * 0.6
    output_tokens = tokens_per_task * 0.4
    monthly_tasks = daily_tasks * 30

    input_cost = (input_tokens / 1000) * model_price["input"] * monthly_tasks
    output_cost = (output_tokens / 1000) * model_price["output"] * monthly_tasks
    total = input_cost + output_cost

    return (
        f"**Cost Estimate for {system_type} system ({num_agents} agents, {model_id}):**\n"
        f"- Daily tasks: {daily_tasks}\n"
        f"- Monthly tasks: {monthly_tasks}\n"
        f"- Tokens per task: ~{tokens_per_task:,}\n"
        f"- Input cost: ${input_cost:.2f}/month\n"
        f"- Output cost: ${output_cost:.2f}/month\n"
        f"- **Total: ${total:.2f}/month**\n"
        f"- Avg latency: ~{1500 + 800 * num_agents}ms per request"
    )


# ---------------------------------------------------------------------------
# DB-sourced resource-aware tools (ProposalV2 resource discovery).
# Each goes through resource_analyzer async helpers; policy-gate wraps the
# usual short-circuit (agent_id="" for the Expert Agent → allow).
# ---------------------------------------------------------------------------


@tool
@_policy_checked("list_workspace_mcp_servers")
def list_workspace_mcp_servers() -> str:
    """List MCP servers available to the workspace (via MOBs and any workspace bindings).

    MCPs are the bridge to external tools; the Expert Agent MUST bind
    concrete MCP IDs to agents in the proposal rather than assuming generic
    tool access.
    """
    try:
        rows = _run(
            lambda s: resource_analyzer.list_workspace_mcp_servers(s, _current_workspace_id)
        )
        if not rows:
            return "No MCP servers bound to this workspace's MOBs."
        lines = ["**MCP servers available to workspace:**"]
        for r in rows:
            lines.append(
                f"  - id=`{r['id']}` name={r['name']} source={r.get('source', 'mob')}"
                f" (bound via {len(r.get('mob_ids', []))} MOB(s))"
            )
        return "\n".join(lines)
    except Exception as e:
        logger.warning("list_workspace_mcp_servers failed", exc_info=True)
        return f"Error listing MCP servers: {e}"


@tool
@_policy_checked("list_workspace_knowledge_bases")
def list_workspace_knowledge_bases() -> str:
    """List knowledge bases bound to the workspace for RAG retrieval.

    KBs should be explicitly bound to agents that need grounded answers.
    """
    try:
        rows = _run(
            lambda s: resource_analyzer.list_workspace_knowledge_bases(s, _current_workspace_id)
        )
        if not rows:
            return "No knowledge bases bound to this workspace."
        lines = ["**Knowledge bases bound to workspace:**"]
        for r in rows:
            lines.append(f"  - id=`{r['id']}`")
        return "\n".join(lines)
    except Exception as e:
        logger.warning("list_workspace_knowledge_bases failed", exc_info=True)
        return f"Error listing knowledge bases: {e}"


@tool
@_policy_checked("list_workspace_guardrails")
def list_workspace_guardrails() -> str:
    """List guardrails that apply to this workspace, with their full policy types.

    Mandatory guardrails MUST be bound to every agent in the proposal.
    """
    try:
        rows = _run(
            lambda s: resource_analyzer.list_workspace_guardrails(
                s, _current_workspace_id, _current_user_id,
            )
        )
        if not rows:
            return "No guardrails visible to this workspace."
        lines = ["**Guardrails for workspace:**"]
        for r in rows:
            mand = " (MANDATORY)" if r.get("is_mandatory") else ""
            ptypes = ", ".join(r.get("policy_types") or []) or "—"
            lines.append(
                f"  - id=`{r['id']}` name={r['name']} scope={r.get('scope_type')}"
                f" policies=[{ptypes}]{mand}"
            )
        return "\n".join(lines)
    except Exception as e:
        logger.warning("list_workspace_guardrails failed", exc_info=True)
        return f"Error listing guardrails: {e}"


@tool
@_policy_checked("list_cedar_policies")
def list_cedar_policies() -> str:
    """List Cedar policies that apply to this workspace across org/dept/workspace/mob/agent scopes."""
    try:
        rows = _run(
            lambda s: resource_analyzer.list_cedar_policies(s, _current_workspace_id)
        )
        if not rows:
            return "No active Cedar policies apply to this workspace."
        lines = ["**Cedar policies applying to workspace:**"]
        for r in rows:
            lines.append(
                f"  - id=`{r['id']}` scope={r['scope_level']}:{r.get('scope_id') or '*'}"
                f" v{r.get('version', '?')}"
            )
        return "\n".join(lines)
    except Exception as e:
        logger.warning("list_cedar_policies failed", exc_info=True)
        return f"Error listing Cedar policies: {e}"


@tool
@_policy_checked("get_skill_detail")
def get_skill_detail(skill_id: str) -> str:
    """Fetch SKILL.md content and code artifact S3 key for a specific skill.

    Use this to decide whether a skill is a good fit for a proposed agent
    before binding it in the proposal.

    Args:
        skill_id: UUID of the skill to inspect.
    """
    try:
        detail = _run(lambda s: resource_analyzer.get_skill_detail(s, skill_id))
        if not detail:
            return f"Skill {skill_id} not found."
        return json.dumps(
            {
                "id": detail["id"],
                "name": detail["name"],
                "category": detail.get("category"),
                "skill_type": detail.get("skill_type"),
                "version": detail.get("version_number"),
                "skill_md": (detail.get("skill_md") or "")[:4000],
                "code_artifact_s3_key": detail.get("code_artifact_s3_key"),
                "api_config": detail.get("api_config"),
            },
            default=str,
            indent=2,
        )
    except Exception as e:
        logger.warning("get_skill_detail failed for %s", skill_id, exc_info=True)
        return f"Error fetching skill detail: {e}"
