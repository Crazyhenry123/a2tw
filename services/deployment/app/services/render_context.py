"""Render context for the Jinja template pack.

Every field a template can read is declared here. StrictUndefined in
the engine means a template referencing an undeclared field raises at
render time — no silent empty strings, no typos.

This is the *only* surface templates are allowed to depend on. If a
future template needs new data, it gets a new field here first; the
dataclass review is the template review.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class AgentRenderCtx:
    """Per-agent slice of render data, aligned with ProposalV2 AgentBinding."""

    name: str                       # original name from the proposal
    safe_name: str                  # snake_case identifier, safe for Python symbols
    role: str
    model_id: str
    system_prompt: str              # raw; template escapes triple-quotes
    skills: tuple[str, ...]         # skill UUIDs (authorized per Phase 1)
    mcp_servers: tuple[str, ...]
    guardrails: tuple[str, ...]

    # Phase 3: gateway-target allowlist this agent's code should pass
    # to a2tw_runtime.load_gateway_tools(). Derived by the package
    # builder from SkillResolver output (ResolvedSkill.gateway_target_name)
    # plus MCP refs. Empty tuple is valid — means the agent uses only
    # MD skills loaded from disk.
    gateway_allowlist: tuple[str, ...] = ()


@dataclass(frozen=True)
class RenderContext:
    """Full context passed to TemplateEngine.render_pack.

    Templates receive this as `ctx` in their Jinja namespace plus each
    top-level field as a convenience (e.g. `agents`, `region`). The
    convenience aliases are populated by TemplateEngine, not here.
    """

    agents: tuple[AgentRenderCtx, ...]
    topology_type: str              # single | supervisor_executor | serial_pipeline
    entry_agent: str                # safe_name of the topology's entry agent
    timeout_seconds: int
    region: str

    # Empty-input safety: if the proposal has no agents, synthesize one
    # default so generated code still imports cleanly. The template
    # reads `agents` as-is; this field records whether that synthesis
    # happened for audit/debug.
    synthesized_default: bool = False

    # Keep a raw-proposal reference for future fields without bloating
    # the positional arg list. Templates MUST NOT read this directly —
    # introduce a typed field above instead.
    _proposal_ref: dict = field(default_factory=dict, compare=False, repr=False)
