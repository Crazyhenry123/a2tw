"""ProposalV2 round-trip tests.

Covers:
    * v1→v2 mapping (happy path and edge cases)
    * JSON serialization of a v2 payload and reconstruction via
      ``load_v2_from_row`` (simulating the JSONB storage path).
    * ``extract_proposal`` parsing the ```proposal``` fenced block.
"""

from __future__ import annotations

import json

import pytest

from app.schemas.proposals import (
    AgentBinding,
    ProposalV2,
    RuntimeConfig,
    TopologyConfig,
    is_v2_payload,
    v1_to_v2,
)
from app.services.proposal_builder import (
    _to_v2,  # exercised directly for unit-scope coverage
    extract_proposal,
    load_v2_from_row,
)


def _base_v2() -> ProposalV2:
    return ProposalV2(
        id="00000000-0000-0000-0000-000000000001",
        workspace_id="00000000-0000-0000-0000-0000000000aa",
        session_id="00000000-0000-0000-0000-0000000000bb",
        system_type="multi-agent research assistant",
        description="A team of researchers.",
        agents=[
            AgentBinding(
                name="supervisor", role="supervisor", system_prompt="coord",
                model_id="anthropic.claude-sonnet-4-6-20250514-v1:0",
                guardrails=["g1"],
            ),
            AgentBinding(
                name="researcher", role="executor", system_prompt="research",
                model_id="anthropic.claude-sonnet-4-6-20250514-v1:0",
                skills=["s1"], mcp_servers=["m1"], knowledge_bases=["kb1"],
                data_sources=["ds1"], guardrails=["g1"],
                memory_config={"scope": "session", "ttl_days": 7},
            ),
        ],
        topology=TopologyConfig(
            type="supervisor_executor",
            entry_agent="supervisor",
            connections=[{"from": "supervisor", "to": "researcher"}],
        ),
        runtime_config=RuntimeConfig(timeout_seconds=120, max_concurrent_sessions=5),
        policies=["cedar-1"],
        resource_estimate={"monthly_cost_usd": 42.0, "avg_latency_ms": 1800},
    )


def test_v2_model_serializes_and_reloads_losslessly():
    prop = _base_v2()
    payload = prop.model_dump(mode="json")
    # Round-trip via JSON string (mirrors JSONB storage path)
    blob = json.dumps(payload)
    loaded = ProposalV2.model_validate(json.loads(blob))
    assert loaded == prop
    assert loaded.schema_version == "v2"


def test_is_v2_payload_flag():
    assert is_v2_payload({"schema_version": "v2"})
    assert not is_v2_payload({"system_type": "multi_agent"})
    assert not is_v2_payload(None)
    assert not is_v2_payload("not a dict")


def test_v1_to_v2_happy_path():
    v1 = {
        "system_type": "multi_agent",
        "architecture": {
            "pattern": "supervisor_executor",
            "agents": [
                {"name": "boss", "role": "supervisor", "model": "anthropic.claude-opus-4-6-v1"},
                {"name": "doer", "role": "executor", "model": "anthropic.claude-sonnet-4-6-v1"},
            ],
            "connections": [{"from": "boss", "to": "doer", "condition": "always"}],
        },
        "orchestration_plan": {"entry_point": "boss", "flow": [], "max_iterations": 3},
        "resource_estimate": {"monthly_cost_usd": 10.0},
    }
    v2 = v1_to_v2(
        v1,
        proposal_id="pid", workspace_id="wid", session_id="sid", version=2,
    )
    assert v2.schema_version == "v2"
    assert v2.id == "pid"
    assert v2.version == 2
    assert [a.name for a in v2.agents] == ["boss", "doer"]
    assert v2.agents[0].role == "supervisor"
    assert v2.agents[1].role == "executor"
    assert v2.topology.type == "supervisor_executor"
    assert v2.topology.entry_agent == "boss"
    assert v2.resource_estimate["monthly_cost_usd"] == 10.0


def test_v1_to_v2_handles_missing_fields():
    v2 = v1_to_v2({}, proposal_id="pid", workspace_id="wid", session_id="sid")
    assert v2.topology.type == "single"
    # A synthetic agent is created so downstream schema is valid.
    assert len(v2.agents) == 1
    assert v2.agents[0].name == "agent_1"
    assert v2.topology.entry_agent == v2.agents[0].name


def test_v1_to_v2_coerces_loose_role_and_topology_strings():
    v1 = {
        "architecture": {
            "pattern": "parallel-pool",
            "agents": [
                {"name": "x", "role": "pipeline-stage 1"},
                {"name": "y", "role": "domain expert"},
            ],
            "connections": [],
        },
    }
    v2 = v1_to_v2(v1, proposal_id="p", workspace_id="w", session_id="s")
    assert v2.topology.type == "swarm"  # "parallel" → swarm
    assert v2.agents[0].role == "pipeline_stage"
    assert v2.agents[1].role == "specialist"


def test_to_v2_accepts_direct_v2_payload():
    prop = _base_v2()
    dumped = prop.model_dump(mode="json")
    # strip wrapper fields to simulate what the agent emits in the fenced block
    for k in ("id", "workspace_id", "session_id", "version"):
        dumped.pop(k, None)
    v2 = _to_v2(dumped, proposal_id="pid", workspace_id="wid", session_id="sid", version=3)
    assert v2.id == "pid"
    assert v2.workspace_id == "wid"
    assert v2.version == 3
    assert v2.agents[0].name == "supervisor"


def test_load_v2_from_row_v2_architecture():
    prop = _base_v2()
    row = {
        "id": prop.id, "workspace_id": prop.workspace_id, "session_id": prop.session_id,
        "version": prop.version,
        "architecture": prop.model_dump(mode="json"),
    }
    loaded = load_v2_from_row(row)
    assert loaded is not None
    assert loaded.system_type == prop.system_type


def test_load_v2_from_row_upgrades_v1_architecture():
    row = {
        "id": "pid", "workspace_id": "wid", "session_id": "sid", "version": 1,
        "architecture": {
            "system_type": "multi_agent",
            "architecture": {
                "pattern": "serial_pipeline",
                "agents": [{"name": "a", "role": "executor", "model": "m"}],
                "connections": [],
            },
        },
    }
    loaded = load_v2_from_row(row)
    assert loaded is not None
    assert loaded.topology.type == "serial_pipeline"


def test_extract_proposal_parses_fenced_block():
    text = (
        "preamble\n"
        "```proposal\n"
        '{"schema_version": "v2", "system_type": "x"}\n'
        "```\n"
        "postamble"
    )
    parsed = extract_proposal(text)
    assert parsed == {"schema_version": "v2", "system_type": "x"}


def test_extract_proposal_missing_returns_none():
    assert extract_proposal("no block here") is None


def test_extract_proposal_invalid_json_returns_none():
    assert extract_proposal("```proposal\nnot-json\n```") is None
