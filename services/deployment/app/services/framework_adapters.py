"""Framework adapter interface for agent deployment.

Abstracts agent code generation so the deployment service can package agents
for different frameworks (Strands, LangGraph, CrewAI) behind a common interface.
Strands is the default and only implemented adapter for Phase 1.
"""

from __future__ import annotations

import json
import re
import textwrap
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class AgentSpec:
    """Specification for a single agent within a system."""

    name: str
    role: str = ""
    model_id: str = "us.anthropic.claude-sonnet-4-6-v1"
    system_prompt: str = ""
    tools: list[str] = field(default_factory=list)
    skills: list[dict] = field(default_factory=list)
    mcp_servers: list[dict] = field(default_factory=list)


@dataclass
class TopologySpec:
    """Specification for how agents are orchestrated."""

    pattern: str = "supervisor_executor"  # serial_pipeline, parallel, supervisor_executor, custom
    entry_point: str = ""
    connections: list[dict] = field(default_factory=list)
    max_iterations: int = 5


@dataclass
class AgentBundle:
    """Deployable agent code bundle."""

    entry_point_code: str  # Python source for main entry point
    requirements: str  # pip requirements.txt content
    config: dict[str, Any]  # Runtime configuration JSON
    tool_definitions: list[dict]  # Tool specs for gateway registration
    additional_files: dict[str, str] = field(default_factory=dict)  # filename → content


class AgentFrameworkAdapter(ABC):
    """Abstract interface for framework-specific agent code generation.

    Each adapter knows how to generate a deployable code bundle for
    a specific agent framework (Strands, LangGraph, CrewAI, etc.).
    """

    @abstractmethod
    def generate_bundle(
        self,
        agents: list[AgentSpec],
        topology: TopologySpec,
        guardrail_ids: list[str],
        memory_config: dict,
        region: str,
    ) -> AgentBundle:
        """Generate a complete deployable agent bundle."""
        ...

    @abstractmethod
    def framework_name(self) -> str:
        """Return the framework identifier."""
        ...

    def generate_v2_bundle(self, proposal: dict, region: str) -> dict[str, str]:
        """Generate per-agent source layout from a ProposalV2 dict.

        Default raises NotImplementedError; adapters that support
        ProposalV2 bindings (e.g. StrandsAdapter) override this.
        """
        raise NotImplementedError


class StrandsAdapter(AgentFrameworkAdapter):
    """Generates Strands Agents SDK code bundles for AgentCore deployment.

    Uses BedrockAgentCoreApp wrapper for seamless AgentCore integration.
    Supports single-agent and multi-agent (supervisor-executor) topologies.
    """

    def framework_name(self) -> str:
        return "strands"

    def generate_bundle(
        self,
        agents: list[AgentSpec],
        topology: TopologySpec,
        guardrail_ids: list[str],
        memory_config: dict,
        region: str,
    ) -> AgentBundle:
        if len(agents) == 1:
            code = self._generate_single_agent(agents[0], guardrail_ids, region)
        elif topology.pattern == "supervisor_executor":
            code = self._generate_supervisor_executor(agents, topology, guardrail_ids, region)
        elif topology.pattern == "serial_pipeline":
            code = self._generate_pipeline(agents, topology, guardrail_ids, region)
        else:
            code = self._generate_supervisor_executor(agents, topology, guardrail_ids, region)

        # Collect tool definitions for gateway registration
        tool_defs = []
        for agent in agents:
            for skill in agent.skills:
                tool_defs.append({
                    "name": skill.get("name", ""),
                    "description": skill.get("description", ""),
                    "agent": agent.name,
                })
            for mcp in agent.mcp_servers:
                tool_defs.append({
                    "name": f"mcp:{mcp.get('name', '')}",
                    "description": f"MCP Server: {mcp.get('name', '')}",
                    "type": "mcp_server",
                    "agent": agent.name,
                })

        config = {
            "framework": "strands",
            "region": region,
            "agents": [{"name": a.name, "role": a.role, "model_id": a.model_id} for a in agents],
            "topology": topology.pattern,
            "guardrail_ids": guardrail_ids,
            "memory": memory_config,
        }

        return AgentBundle(
            entry_point_code=code,
            requirements=self._generate_requirements(),
            config=config,
            tool_definitions=tool_defs,
        )

    def _generate_single_agent(self, agent: AgentSpec, guardrail_ids: list[str], region: str) -> str:
        return textwrap.dedent(f'''\
            """A2TW Deployed Agent — Single Agent Runtime.

            Generated by Agent2TheWorld deployment service.
            Framework: Strands Agents SDK
            Agent: {agent.name} ({agent.role})
            """

            import logging
            from strands import Agent
            from strands.models import BedrockModel
            from bedrock_agentcore.runtime import BedrockAgentCoreApp

            logging.basicConfig(level=logging.INFO)
            logger = logging.getLogger(__name__)

            app = BedrockAgentCoreApp()

            SYSTEM_PROMPT = """{self._escape(agent.system_prompt or f"You are {agent.name}, a {agent.role} agent.")}"""

            model = BedrockModel(
                model_id="{agent.model_id}",
                region_name="{region}",
            )

            agent_instance = Agent(
                model=model,
                system_prompt=SYSTEM_PROMPT,
                tools=[],  # Tools provided via AgentCore Gateway
            )

            @app.entrypoint
            def handle(payload: dict) -> dict:
                """Process incoming request."""
                user_input = payload.get("input", payload.get("message", ""))
                session_id = payload.get("session_id", "")

                logger.info("Processing request for agent {agent.name}: %s", user_input[:100])

                result = agent_instance(user_input)
                response_text = str(result)

                return {{
                    "output": response_text,
                    "agent": "{agent.name}",
                    "session_id": session_id,
                }}

            if __name__ == "__main__":
                app.run()
        ''')

    def _generate_supervisor_executor(
        self,
        agents: list[AgentSpec],
        topology: TopologySpec,
        guardrail_ids: list[str],
        region: str,
    ) -> str:
        supervisor = next((a for a in agents if "supervisor" in a.role.lower()), agents[0])
        executors = [a for a in agents if a.name != supervisor.name]

        executor_defs = "\n".join([
            f'    "{a.name}": Agent(model=model, system_prompt="""{self._escape(a.system_prompt or f"You are {a.name}, a {a.role}.")}""", tools=[]),'
            for a in executors
        ])

        return textwrap.dedent(f'''\
            """A2TW Deployed Agent — Supervisor-Executor Multi-Agent Runtime.

            Generated by Agent2TheWorld deployment service.
            Framework: Strands Agents SDK
            Supervisor: {supervisor.name}
            Executors: {", ".join(a.name for a in executors)}
            """

            import logging
            from strands import Agent, tool
            from strands.models import BedrockModel
            from bedrock_agentcore.runtime import BedrockAgentCoreApp

            logging.basicConfig(level=logging.INFO)
            logger = logging.getLogger(__name__)

            app = BedrockAgentCoreApp()

            model = BedrockModel(
                model_id="{supervisor.model_id}",
                region_name="{region}",
            )

            # Executor agents (exposed as tools to supervisor)
            executors = {{
            {executor_defs}
            }}

            # Create tool wrappers for each executor
            executor_tools = []
            for name, executor in executors.items():
                @tool(name=f"delegate_to_{{name}}", description=f"Delegate a task to the {{name}} agent")
                def delegate(task: str, agent_name: str = name) -> str:
                    return str(executors[agent_name](task))
                executor_tools.append(delegate)

            supervisor_agent = Agent(
                model=model,
                system_prompt="""{self._escape(supervisor.system_prompt or f"You are {supervisor.name}, a supervisor agent. Delegate tasks to your team: {', '.join(a.name for a in executors)}.")}""",
                tools=executor_tools,
            )

            @app.entrypoint
            def handle(payload: dict) -> dict:
                user_input = payload.get("input", payload.get("message", ""))
                session_id = payload.get("session_id", "")

                logger.info("Supervisor processing: %s", user_input[:100])
                result = supervisor_agent(user_input)

                return {{
                    "output": str(result),
                    "agent": "{supervisor.name}",
                    "session_id": session_id,
                }}

            if __name__ == "__main__":
                app.run()
        ''')

    def _generate_pipeline(
        self,
        agents: list[AgentSpec],
        topology: TopologySpec,
        guardrail_ids: list[str],
        region: str,
    ) -> str:
        agent_names = [a.name for a in agents]
        return textwrap.dedent(f'''\
            """A2TW Deployed Agent — Serial Pipeline Multi-Agent Runtime.

            Generated by Agent2TheWorld deployment service.
            Framework: Strands Agents SDK
            Pipeline: {" → ".join(agent_names)}
            """

            import logging
            from strands import Agent
            from strands.models import BedrockModel
            from bedrock_agentcore.runtime import BedrockAgentCoreApp

            logging.basicConfig(level=logging.INFO)
            logger = logging.getLogger(__name__)

            app = BedrockAgentCoreApp()

            model = BedrockModel(
                model_id="{agents[0].model_id}",
                region_name="{region}",
            )

            pipeline_agents = [
            {"".join(f'    Agent(model=model, system_prompt="""{self._escape(a.system_prompt or f"You are {a.name}, stage in a pipeline.")}""", tools=[]),{chr(10)}' for a in agents)}]

            PIPELINE_NAMES = {json.dumps(agent_names)}

            @app.entrypoint
            def handle(payload: dict) -> dict:
                user_input = payload.get("input", payload.get("message", ""))
                session_id = payload.get("session_id", "")

                current_input = user_input
                for i, agent in enumerate(pipeline_agents):
                    name = PIPELINE_NAMES[i]
                    logger.info("Pipeline stage %d (%s): %s", i, name, current_input[:80])
                    result = agent(current_input)
                    current_input = str(result)

                return {{
                    "output": current_input,
                    "pipeline": PIPELINE_NAMES,
                    "session_id": session_id,
                }}

            if __name__ == "__main__":
                app.run()
        ''')

    def _generate_requirements(self) -> str:
        return textwrap.dedent("""\
            strands-agents>=1.0
            strands-agents-tools>=0.4
            boto3>=1.35
            bedrock-agentcore>=0.1
        """)

    # Python identifier regex — agent names are used as module filenames,
    # import names, and BUILDERS dict keys, so we must reject anything that
    # isn't a valid Python identifier to avoid generating broken source.
    _IDENT_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")

    @classmethod
    def _safe_name(cls, name: str) -> str:
        """Return a Python-identifier-safe version of *name*.

        Agent names come from the Expert Agent and often look like
        "Chief Intelligence Officer" or "Business Analyst" — spaces,
        hyphens, emoji all show up. They're used as module filenames,
        import names, and BUILDERS dict keys, so we must coerce to a
        valid identifier rather than reject. Non-identifier characters
        get replaced with underscores and a leading digit (or empty)
        gets prefixed. Still blocks quotes, backslashes, dots, and any
        other template-injection characters by stripping them to ``_``.
        """
        if not name:
            raise ValueError("Agent name is empty")
        if cls._IDENT_RE.match(name):
            return name
        coerced = re.sub(r"[^0-9A-Za-z_]", "_", name)
        if not coerced or not coerced[0].isalpha() and coerced[0] != "_":
            coerced = f"agent_{coerced}"
        # Collapse runs of underscores for readability.
        coerced = re.sub(r"_+", "_", coerced).strip("_") or "agent"
        if not cls._IDENT_RE.match(coerced):
            # Safety net — should never happen given the regex above,
            # but makes the contract explicit.
            raise ValueError(
                f"Could not coerce agent name {name!r} to an identifier"
            )
        return coerced

    @staticmethod
    def _escape(s: str) -> str:
        # Order matters: escape backslashes first so we don't double-escape
        # the ones we produce when escaping the triple-quote sequence.
        return s.replace("\\", "\\\\").replace('"""', r'\"\"\"')

    # ── ProposalV2 generation ─────────────────────────────────────────
    #
    # Phase 2: delegates to the Jinja `strands/v1` template pack. The
    # f-string-based _v2_* methods were removed because they emitted
    # invalid Python for multi-agent proposals (textwrap.dedent collapsed
    # the common indent prefix when a multi-line interpolation had zero
    # indent). The Jinja pack is the source of truth going forward.

    def generate_v2_bundle(
        self,
        proposal: dict,
        region: str,
    ) -> dict[str, str]:
        """Generate per-agent source files + entry_point from a ProposalV2.

        Layout:
          src/__init__.py          — package marker
          src/agents/__init__.py   — re-exports build_agent per agent
          src/agents/{name}.py     — one file per AgentBinding
          src/entry_point.py       — BedrockAgentCoreApp wiring
        """
        # Local import to avoid a cycle: template_engine imports from
        # render_context only.
        from app.services.render_context import AgentRenderCtx, RenderContext
        from app.services.template_engine import TemplateEngine

        bindings = proposal.get("agents", []) or []
        topology = proposal.get("topology", {}) or {}
        runtime_config = proposal.get("runtime_config", {}) or {}
        # Internal-only key written by PackageBuilder from Phase 1 resolver
        # output. Normal ProposalV2 callers never set it.
        allowlist_map: dict[str, list[str]] = (
            proposal.get("__a2tw_gateway_allowlist") or {}
        )

        agents: list[AgentRenderCtx] = []
        for b in bindings:
            name = b.get("name", "agent")
            safe_name = self._safe_name(name)
            role = b.get("role", "specialist")
            agents.append(
                AgentRenderCtx(
                    name=name,
                    safe_name=safe_name,
                    role=role,
                    model_id=b.get(
                        "model_id", "us.anthropic.claude-sonnet-4-6-v1",
                    ),
                    system_prompt=b.get(
                        "system_prompt", f"You are {name}, a {role}.",
                    ),
                    skills=tuple(b.get("skills") or ()),
                    mcp_servers=tuple(b.get("mcp_servers") or ()),
                    guardrails=tuple(b.get("guardrails") or ()),
                    gateway_allowlist=tuple(
                        allowlist_map.get(safe_name, ())
                    ),
                )
            )

        synthesized = False
        if not agents:
            # Generated code must still import cleanly even when the
            # proposal has no agents (e.g. scan preview of a blank draft).
            agents.append(
                AgentRenderCtx(
                    name="default_agent",
                    safe_name="default_agent",
                    role="executor",
                    model_id="us.anthropic.claude-sonnet-4-6-v1",
                    system_prompt="You are default_agent, an executor.",
                    skills=(),
                    mcp_servers=(),
                    guardrails=(),
                )
            )
            synthesized = True

        entry_raw = topology.get("entry_agent") or agents[0].name
        entry_safe = self._safe_name(entry_raw)
        # P2-1 fix: if topology names an entry_agent that doesn't
        # match any binding, the generated BUILDERS[ENTRY_AGENT] lookup
        # would KeyError at cold start. Fall back to the first agent
        # with a loud warning rather than ship broken Python.
        agent_safes = {a.safe_name for a in agents}
        if entry_safe not in agent_safes:
            import logging
            logger = logging.getLogger(__name__)
            logger.warning(
                "entry_agent %r not in %s; falling back to %r",
                entry_safe, sorted(agent_safes), agents[0].safe_name,
            )
            entry_safe = agents[0].safe_name

        ctx = RenderContext(
            agents=tuple(agents),
            topology_type=topology.get("type", "single"),
            entry_agent=entry_safe,
            timeout_seconds=runtime_config.get("timeout_seconds", 900),
            region=region,
            synthesized_default=synthesized,
            _proposal_ref=proposal,
        )

        engine = TemplateEngine()
        return engine.render_pack("strands/v1", ctx)


# Registry of available adapters
ADAPTERS: dict[str, type[AgentFrameworkAdapter]] = {
    "strands": StrandsAdapter,
}


def get_adapter(framework: str = "strands") -> AgentFrameworkAdapter:
    """Get an adapter instance by framework name."""
    adapter_cls = ADAPTERS.get(framework)
    if not adapter_cls:
        raise ValueError(f"Unknown framework: {framework}. Available: {list(ADAPTERS.keys())}")
    return adapter_cls()
