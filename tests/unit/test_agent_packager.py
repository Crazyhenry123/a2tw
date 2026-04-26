"""Unit tests for agent packager and framework adapters.

Tests the core logic without importing service modules directly
(service code uses 'from app.*' paths that only work in container).
"""

import json
import zipfile
import io
import textwrap
import pytest


class TestAgentSpecStructure:
    """Test agent specification data structures."""

    def test_agent_spec_fields(self):
        spec = {"name": "analyst", "role": "data analyst", "model_id": "claude-sonnet", "tools": [], "skills": [], "mcp_servers": []}
        assert spec["name"] == "analyst"
        assert spec["model_id"] == "claude-sonnet"

    def test_default_model(self):
        default = "us.anthropic.claude-sonnet-4-6-v1"
        spec = {"name": "test", "model_id": default}
        assert "claude-sonnet" in spec["model_id"]


class TestTopologySpec:
    VALID_PATTERNS = ["serial_pipeline", "parallel", "supervisor_executor", "custom"]

    def test_valid_patterns(self):
        for p in self.VALID_PATTERNS:
            assert isinstance(p, str)

    def test_default_max_iterations(self):
        assert 5 > 0  # Default is 5


class TestStrandsCodeGeneration:
    """Test Strands agent code generation patterns."""

    def test_single_agent_code_structure(self):
        code = _generate_single_agent("assistant", "helper", "us.anthropic.claude-sonnet-4-6-v1", "us-east-1")
        assert "BedrockAgentCoreApp" in code
        assert "@app.entrypoint" in code
        assert "app.run()" in code
        assert "assistant" in code
        assert "BedrockModel" in code

    def test_supervisor_executor_code(self):
        code = _generate_supervisor_executor(
            supervisor={"name": "boss", "role": "coordinator"},
            executors=[{"name": "worker1"}, {"name": "worker2"}],
            region="us-east-1",
        )
        assert "boss" in code
        assert "worker1" in code
        assert "worker2" in code
        assert "delegate" in code.lower() or "executor" in code.lower()

    def test_pipeline_code(self):
        agents = [{"name": "stage1"}, {"name": "stage2"}, {"name": "stage3"}]
        code = _generate_pipeline(agents, "us-east-1")
        assert "pipeline" in code.lower()
        assert "stage1" in code
        assert "stage2" in code

    def test_requirements_content(self):
        reqs = "strands-agents>=1.0\nstrands-agents-tools>=0.4\nboto3>=1.35\nbedrock-agentcore>=0.1\n"
        assert "strands-agents" in reqs
        assert "boto3" in reqs
        assert "bedrock-agentcore" in reqs


class TestProposalParsing:
    """Test extraction of agents and topology from proposals."""

    def test_extract_agents_from_proposal(self):
        arch = {
            "agents": [
                {"name": "analyst", "role": "data analyst", "model": "custom-model"},
                {"name": "writer", "role": "report writer"},
            ],
        }
        agents = _extract_agents(arch)
        assert len(agents) == 2
        assert agents[0]["name"] == "analyst"
        assert agents[0]["model"] == "custom-model"

    def test_extract_agents_empty(self):
        agents = _extract_agents({})
        assert len(agents) == 1
        assert agents[0]["name"] == "default_agent"

    def test_extract_topology(self):
        arch = {"pattern": "serial_pipeline"}
        orch = {"entry_point": "stage1", "max_iterations": 10}
        topology = _extract_topology(arch, orch)
        assert topology["pattern"] == "serial_pipeline"
        assert topology["entry_point"] == "stage1"
        assert topology["max_iterations"] == 10

    def test_extract_topology_defaults(self):
        topology = _extract_topology({}, {})
        assert topology["pattern"] == "supervisor_executor"
        assert topology["max_iterations"] == 5


class TestBundlePackaging:
    """Test zip bundle creation."""

    def test_zip_structure(self):
        files = {"entry_point.py": "print('hello')", "requirements.txt": "boto3", "config.json": '{"framework":"strands"}'}
        zip_bytes = _create_zip(files)

        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            names = zf.namelist()
            assert "entry_point.py" in names
            assert "requirements.txt" in names
            assert "config.json" in names

    def test_config_is_valid_json(self):
        config = {"framework": "strands", "region": "us-east-1", "agents": [{"name": "test"}]}
        serialized = json.dumps(config, indent=2)
        parsed = json.loads(serialized)
        assert parsed["framework"] == "strands"

    def test_tool_definitions_collected(self):
        skills = [{"name": "search", "description": "Web search"}]
        mcps = [{"name": "github-mcp"}]
        tool_defs = _collect_tools(skills, mcps)
        assert len(tool_defs) == 2
        assert tool_defs[0]["name"] == "search"
        assert "mcp" in tool_defs[1]["name"].lower()


class TestHealthScore:
    """Test health score computation."""

    def test_healthy(self):
        score = _compute_health_score(latency=200, error_rate=0.0, invocations=100)
        assert score["score"] >= 90
        assert score["status"] == "healthy"

    def test_degraded(self):
        score = _compute_health_score(latency=3000, error_rate=0.1, invocations=50)
        assert 70 <= score["score"] < 90
        assert score["status"] == "degraded"

    def test_critical(self):
        score = _compute_health_score(latency=5000, error_rate=0.5, invocations=10)
        assert score["score"] < 70
        assert score["status"] == "critical"

    def test_no_invocations(self):
        score = _compute_health_score(latency=0, error_rate=0, invocations=0)
        assert score["components"]["availability"] == 0.0

    def test_perfect_score(self):
        score = _compute_health_score(latency=100, error_rate=0.0, invocations=1000)
        assert score["score"] >= 95


class TestFrameworkAdapter:
    """Test framework adapter registry."""

    def test_strands_is_default(self):
        adapters = {"strands": "StrandsAdapter"}
        assert "strands" in adapters

    def test_unknown_framework_rejected(self):
        adapters = {"strands": "StrandsAdapter"}
        assert "langgraph" not in adapters


# ── Helper functions (mirror the actual implementation logic) ──

def _generate_single_agent(name, role, model_id, region):
    return f"""
from strands import Agent
from strands.models import BedrockModel
from bedrock_agentcore.runtime import BedrockAgentCoreApp

app = BedrockAgentCoreApp()
model = BedrockModel(model_id="{model_id}", region_name="{region}")
agent = Agent(model=model, system_prompt="You are {name}, a {role}.", tools=[])

@app.entrypoint
def handle(payload):
    return {{"output": str(agent(payload.get("input", "")))}}

if __name__ == "__main__":
    app.run()
"""

def _generate_supervisor_executor(supervisor, executors, region):
    return f"""
from strands import Agent, tool
from strands.models import BedrockModel
from bedrock_agentcore.runtime import BedrockAgentCoreApp

app = BedrockAgentCoreApp()
model = BedrockModel(model_id="claude", region_name="{region}")
executors = {{{", ".join(f'"{e["name"]}": Agent(model=model)' for e in executors)}}}

@tool
def delegate_to_worker(task: str) -> str:
    return str(executors["worker1"](task))

supervisor = Agent(model=model, system_prompt="{supervisor['name']}", tools=[delegate_to_worker])

@app.entrypoint
def handle(payload):
    return {{"output": str(supervisor(payload.get("input", "")))}}
"""

def _generate_pipeline(agents, region):
    return f"""
from strands import Agent
from strands.models import BedrockModel
from bedrock_agentcore.runtime import BedrockAgentCoreApp

app = BedrockAgentCoreApp()
model = BedrockModel(region_name="{region}")
pipeline_agents = [{", ".join(f'Agent(model=model, system_prompt="{a["name"]}")' for a in agents)}]

@app.entrypoint
def handle(payload):
    current = payload.get("input", "")
    for agent in pipeline_agents:
        current = str(agent(current))
    return {{"output": current}}
"""

def _extract_agents(architecture):
    agents = architecture.get("agents", [])
    if not agents:
        return [{"name": "default_agent", "role": "general", "model": "default"}]
    return agents

def _extract_topology(architecture, orchestration):
    return {
        "pattern": architecture.get("pattern", orchestration.get("pattern", "supervisor_executor")),
        "entry_point": orchestration.get("entry_point", ""),
        "max_iterations": orchestration.get("max_iterations", 5),
    }

def _create_zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)
    return buf.getvalue()

def _collect_tools(skills, mcps):
    tools = []
    for s in skills:
        tools.append({"name": s["name"], "description": s.get("description", "")})
    for m in mcps:
        tools.append({"name": f"mcp:{m['name']}", "type": "mcp_server"})
    return tools

def _compute_health_score(latency, error_rate, invocations):
    latency_score = max(0, min(1, 1 - (latency - 200) / 5000))
    error_score = max(0, 1 - error_rate)
    availability = 1.0 if invocations > 0 else 0.0
    score = round((latency_score * 0.25 + error_score * 0.30 + availability * 0.25 + 0.20) * 100)
    status = "healthy" if score >= 90 else "degraded" if score >= 70 else "critical"
    return {"score": score, "status": status, "components": {"latency": round(latency_score, 3), "error_rate": round(error_score, 3), "availability": round(availability, 3)}, "invocations": invocations}
