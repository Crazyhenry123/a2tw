"""System proposal schemas.

* ``ProposalResponse`` is the legacy API payload (v1-shape) returned by the
  existing proposal GET/confirm endpoints.
* ``ProposalV2`` is the canonical contract shared with downstream Phase 3/5
  (packaging / deployment) agents. The exact field names here are referenced
  by those agents — do not rename without coordinating.
* ``SystemProposal`` (v1) is kept for backward compat; ``v1_to_v2`` is a
  best-effort mapper producing sensible defaults where v1 is silent.
"""
from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, ConfigDict


# ---------------------------------------------------------------------------
# v1 legacy shapes (unchanged external contract)
# ---------------------------------------------------------------------------


class ProposalResponse(BaseModel):
    id: str
    workspace_id: str
    session_id: str
    version: int
    system_type: str
    architecture: dict
    orchestration_plan: dict
    resource_estimate: dict
    status: str
    created_at: datetime
    confirmed_at: datetime | None = None


class SystemProposal(BaseModel):
    """v1 in-memory representation used by the extractor before ProposalV2."""

    model_config = ConfigDict(extra="allow")

    system_type: str = "multi_agent"
    architecture: dict = Field(default_factory=dict)
    orchestration_plan: dict = Field(default_factory=dict)
    resource_estimate: dict = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# v2 canonical contract
# ---------------------------------------------------------------------------


class AgentBinding(BaseModel):
    name: str
    role: Literal["supervisor", "executor", "pipeline_stage", "specialist"]
    system_prompt: str
    model_id: str  # e.g. "anthropic.claude-sonnet-4-6-20250514-v1:0"
    skills: list[str] = []          # skill IDs
    mcp_servers: list[str] = []     # MCP IDs
    knowledge_bases: list[str] = [] # KB IDs
    data_sources: list[str] = []    # DS IDs
    guardrails: list[str] = []      # guardrail IDs applied to THIS agent
    memory_config: dict = Field(default_factory=dict)  # scope: session|long_term, ttl_days
    tools: list[str] = []           # AgentCore tool ARNs (optional)


class TopologyConfig(BaseModel):
    type: Literal["single", "supervisor_executor", "serial_pipeline", "swarm", "graph"]
    entry_agent: str                # name of the entry agent
    connections: list[dict] = []    # edges for graph/pipeline; shape: {from, to, condition?}


class RuntimeConfig(BaseModel):
    timeout_seconds: int = 300
    max_concurrent_sessions: int = 10
    network_mode: Literal["PUBLIC", "VPC"] = "PUBLIC"
    environment_variables: dict[str, str] = Field(default_factory=dict)
    # Optional IAM role ARN to assume for this system at runtime. When unset,
    # the platform's default workspace-scoped role is used. Must be an ARN
    # registered under the proposal's owner via the credentials service.
    runtime_role_arn: str | None = None


ProposalStatus = Literal[
    "draft",
    "editing",
    "confirmed",
    "packaging",
    "packaged",
    "signed",
    "deploying",
    "deployed",
]


class ProposalV2(BaseModel):
    schema_version: Literal["v2"] = "v2"
    id: str
    workspace_id: str
    session_id: str
    version: int = 1
    system_type: str                # e.g. "multi-agent research assistant"
    description: str
    agents: list[AgentBinding]
    topology: TopologyConfig
    runtime_config: RuntimeConfig = Field(default_factory=RuntimeConfig)
    policies: list[str] = []        # Cedar policy IDs or inline cedar strings
    resource_estimate: dict = Field(default_factory=dict)  # tokens/cost/latency
    status: ProposalStatus = "draft"
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


# ---------------------------------------------------------------------------
# v1 → v2 best-effort mapper
# ---------------------------------------------------------------------------


_DEFAULT_MODEL_ID = "anthropic.claude-sonnet-4-6-20250514-v1:0"


def _coerce_role(raw: str | None) -> str:
    """Map looser v1 role strings to the v2 role enum."""
    if not raw:
        return "executor"
    r = raw.lower()
    if "supervisor" in r or "coordinator" in r or "manager" in r:
        return "supervisor"
    if "stage" in r or "pipeline" in r or "step" in r:
        return "pipeline_stage"
    if "specialist" in r or "expert" in r:
        return "specialist"
    return "executor"


def _coerce_topology(pattern: str | None) -> str:
    if not pattern:
        return "single"
    p = pattern.lower().replace("-", "_")
    if p in {"single", "supervisor_executor", "serial_pipeline", "swarm", "graph"}:
        return p
    if "supervisor" in p or "executor" in p:
        return "supervisor_executor"
    if "pipeline" in p or "serial" in p:
        return "serial_pipeline"
    if "swarm" in p or "parallel" in p:
        return "swarm"
    return "graph"


def v1_to_v2(
    v1: dict,
    *,
    proposal_id: str,
    workspace_id: str,
    session_id: str,
    version: int = 1,
) -> ProposalV2:
    """Best-effort migration from a v1 proposal dict to a ProposalV2 model.

    v1 shape:
        {
          "system_type": "multi_agent" | "workflow" | "hybrid",
          "architecture": {
              "pattern": "supervisor_executor" | ...,
              "agents": [{"name": str, "role": str, "model": str}, ...],
              "connections": [{"from": str, "to": str, "condition": str}, ...]
          },
          "orchestration_plan": {
              "entry_point": str,
              "flow": [{"from": str, "to": str, "condition": str}],
              "max_iterations": int
          },
          "resource_estimate": {...}
        }
    """
    architecture = v1.get("architecture") or {}
    orchestration = v1.get("orchestration_plan") or {}
    v1_agents = architecture.get("agents") or []

    agents: list[AgentBinding] = []
    for raw_agent in v1_agents:
        agents.append(AgentBinding(
            name=raw_agent.get("name", f"agent_{len(agents)+1}"),
            role=_coerce_role(raw_agent.get("role")),  # type: ignore[arg-type]
            system_prompt=raw_agent.get("system_prompt") or raw_agent.get("role") or "",
            model_id=raw_agent.get("model") or raw_agent.get("model_id") or _DEFAULT_MODEL_ID,
            skills=list(raw_agent.get("skills") or []),
            mcp_servers=list(raw_agent.get("mcp_servers") or []),
            knowledge_bases=list(raw_agent.get("knowledge_bases") or []),
            data_sources=list(raw_agent.get("data_sources") or []),
            guardrails=list(raw_agent.get("guardrails") or []),
            memory_config=dict(raw_agent.get("memory_config") or {}),
            tools=list(raw_agent.get("tools") or []),
        ))

    if not agents:
        # Ensure at least one agent so downstream schema is valid.
        agents.append(AgentBinding(
            name="agent_1",
            role="executor",
            system_prompt="",
            model_id=_DEFAULT_MODEL_ID,
        ))

    entry_agent = (
        orchestration.get("entry_point")
        or (architecture.get("connections") or [{}])[0].get("from")
        or agents[0].name
    )

    topology = TopologyConfig(
        type=_coerce_topology(architecture.get("pattern")),  # type: ignore[arg-type]
        entry_agent=entry_agent,
        connections=list(
            architecture.get("connections")
            or orchestration.get("flow")
            or []
        ),
    )

    description = v1.get("description") or (
        f"{v1.get('system_type', 'multi_agent')} system auto-migrated from v1"
    )

    return ProposalV2(
        id=proposal_id,
        workspace_id=workspace_id,
        session_id=session_id,
        version=version,
        system_type=v1.get("system_type", "multi_agent"),
        description=description,
        agents=agents,
        topology=topology,
        runtime_config=RuntimeConfig(),
        policies=list(v1.get("policies") or []),
        resource_estimate=dict(v1.get("resource_estimate") or {}),
        status="draft",
    )


# ---------------------------------------------------------------------------
# Scanner findings — surfaced on /scan and /confirm
# ---------------------------------------------------------------------------


class ScanFinding(BaseModel):
    severity: Literal["info", "warn", "critical"]
    code: str      # e.g. "UNRESOLVED_SKILL", "NO_GUARDRAIL", "ORPHAN_MCP"
    message: str
    path: str      # JSON path in proposal


def is_v2_payload(data: Any) -> bool:
    """Quick heuristic — does this dict look like a ProposalV2 payload?"""
    return isinstance(data, dict) and data.get("schema_version") == "v2"
