"""Agent Packager — converts proposals into deployable agent code bundles.

Takes a confirmed proposal (architecture + orchestration plan) and workspace
context (agents, skills, MCPs, guardrails) and produces a deployable code
bundle for the selected framework (default: Strands Agents SDK).
"""

import io
import json
import logging
import zipfile
from typing import Any

from app.services.framework_adapters import (
    AgentBundle,
    AgentSpec,
    TopologySpec,
    get_adapter,
)

logger = logging.getLogger(__name__)


class AgentPackager:
    """Converts proposals + workspace context into deployable agent bundles."""

    def __init__(self, framework: str = "strands", region: str = "us-east-1"):
        self._adapter = get_adapter(framework)
        self._region = region

    def package(
        self,
        proposal: dict[str, Any],
        workspace_context: dict[str, Any] | None = None,
        guardrail_ids: list[str] | None = None,
        memory_config: dict[str, Any] | None = None,
    ) -> AgentBundle:
        """Generate a deployable agent bundle from a proposal.

        Args:
            proposal: Confirmed system proposal with architecture + orchestration_plan.
            workspace_context: Optional workspace resources (agents, skills, MCPs).
            guardrail_ids: Bedrock guardrail IDs to enforce.
            memory_config: Memory configuration for the runtime.

        Returns:
            AgentBundle with entry_point_code, requirements, config, tool_definitions.
        """
        architecture = proposal.get("architecture", {})
        orchestration = proposal.get("orchestration_plan", {})
        context = workspace_context or {}

        # Parse agent specs from proposal
        agents = self._extract_agents(architecture, context)
        topology = self._extract_topology(architecture, orchestration)

        # Generate bundle via framework adapter
        bundle = self._adapter.generate_bundle(
            agents=agents,
            topology=topology,
            guardrail_ids=guardrail_ids or [],
            memory_config=memory_config or {},
            region=self._region,
        )

        logger.info(
            "Packaged %d agents with %s topology using %s framework (%d tool defs)",
            len(agents), topology.pattern, self._adapter.framework_name(),
            len(bundle.tool_definitions),
        )

        return bundle

    def package_to_zip(
        self,
        proposal: dict[str, Any],
        workspace_context: dict[str, Any] | None = None,
        guardrail_ids: list[str] | None = None,
        memory_config: dict[str, Any] | None = None,
    ) -> bytes:
        """Generate a zip file (CodeZip artifact) for AgentCore deployment."""
        bundle = self.package(proposal, workspace_context, guardrail_ids, memory_config)

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("entry_point.py", bundle.entry_point_code)
            zf.writestr("requirements.txt", bundle.requirements)
            zf.writestr("config.json", json.dumps(bundle.config, indent=2))
            for filename, content in bundle.additional_files.items():
                zf.writestr(filename, content)

        return buf.getvalue()

    # ── Extraction helpers ─────────────────────────────────────────

    def _extract_agents(
        self, architecture: dict, context: dict,
    ) -> list[AgentSpec]:
        """Extract agent specs from proposal architecture + workspace context."""
        agents = []
        proposal_agents = architecture.get("agents", [])

        # Map workspace agents by name for enrichment
        ws_agents = {a.get("name", "").lower(): a for a in context.get("agents", [])}

        for pa in proposal_agents:
            name = pa.get("name", "agent")
            role = pa.get("role", pa.get("description", ""))
            model_id = pa.get("model", pa.get("model_id", "us.anthropic.claude-sonnet-4-6-v1"))

            # Enrich from workspace agent if available
            ws_agent = ws_agents.get(name.lower(), {})
            system_prompt = ws_agent.get("system_prompt", f"You are {name}, a {role} agent.")
            skills = ws_agent.get("skills", [])
            mcp_servers = ws_agent.get("mcp_servers", [])

            agents.append(AgentSpec(
                name=name,
                role=role,
                model_id=model_id,
                system_prompt=system_prompt,
                tools=pa.get("tools", []),
                skills=skills if isinstance(skills, list) else [],
                mcp_servers=mcp_servers if isinstance(mcp_servers, list) else [],
            ))

        # Fallback: if no agents in proposal, create a default single agent
        if not agents:
            agents.append(AgentSpec(
                name="default_agent",
                role="general-purpose assistant",
                system_prompt="You are a helpful AI assistant.",
            ))

        return agents

    def _extract_topology(
        self, architecture: dict, orchestration: dict,
    ) -> TopologySpec:
        """Extract topology spec from proposal."""
        pattern = architecture.get("pattern", orchestration.get("pattern", "supervisor_executor"))
        entry_point = orchestration.get("entry_point", "")
        connections = architecture.get("connections", orchestration.get("flow", []))
        max_iterations = orchestration.get("max_iterations", 5)

        return TopologySpec(
            pattern=pattern,
            entry_point=entry_point,
            connections=connections,
            max_iterations=max_iterations,
        )
