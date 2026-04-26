"""Unit tests for the pre-confirm proposal scanner.

One test per finding code (plus a happy-path check) so regressions in any
single check are easy to pinpoint.
"""

import pytest

from app.schemas.proposals import AgentBinding, ProposalV2, RuntimeConfig, TopologyConfig
from app.services import proposal_scanner


def _mk_proposal(
    *,
    agents: list[AgentBinding] | None = None,
    entry: str = "a1",
    monthly_cost: float | None = None,
    policies: list[str] | None = None,
) -> ProposalV2:
    agents = agents or [AgentBinding(name="a1", role="executor", system_prompt="s", model_id="m1")]
    resource_estimate: dict = {}
    if monthly_cost is not None:
        resource_estimate["monthly_cost_usd"] = monthly_cost
    return ProposalV2(
        id="00000000-0000-0000-0000-000000000001",
        workspace_id="00000000-0000-0000-0000-0000000000aa",
        session_id="00000000-0000-0000-0000-0000000000bb",
        system_type="multi-agent research",
        description="test",
        agents=agents,
        topology=TopologyConfig(type="single", entry_agent=entry, connections=[]),
        runtime_config=RuntimeConfig(),
        policies=policies or [],
        resource_estimate=resource_estimate,
    )


@pytest.mark.asyncio
async def test_clean_proposal_has_no_findings():
    prop = _mk_proposal()
    findings = await proposal_scanner.scan(prop, workspace_ctx={})
    # No workspace_ctx => we can only trip INVALID_ENTRY; entry_agent matches.
    assert findings == []


@pytest.mark.asyncio
async def test_invalid_entry():
    prop = _mk_proposal(entry="does_not_exist")
    findings = await proposal_scanner.scan(prop, workspace_ctx={})
    codes = [f.code for f in findings]
    assert "INVALID_ENTRY" in codes
    invalid = next(f for f in findings if f.code == "INVALID_ENTRY")
    assert invalid.severity == "critical"
    assert invalid.path == "topology.entry_agent"


@pytest.mark.asyncio
async def test_unresolved_skill_flags_critical():
    agent = AgentBinding(
        name="a1", role="executor", system_prompt="s", model_id="m1",
        skills=["SKILL_UNKNOWN"],
    )
    prop = _mk_proposal(agents=[agent])
    ws = {"bound_skills": [{"id": "SKILL_OK"}]}
    findings = await proposal_scanner.scan(prop, workspace_ctx=ws)
    codes = [f.code for f in findings]
    assert "UNRESOLVED_SKILL" in codes
    assert all(f.severity == "critical" for f in findings if f.code == "UNRESOLVED_SKILL")


@pytest.mark.asyncio
async def test_unresolved_mcp_flags_critical():
    agent = AgentBinding(
        name="a1", role="executor", system_prompt="s", model_id="m1",
        mcp_servers=["MCP_GHOST"],
    )
    prop = _mk_proposal(agents=[agent])
    ws = {"mcp_servers": [{"id": "MCP_REAL"}]}
    findings = await proposal_scanner.scan(prop, workspace_ctx=ws)
    assert any(f.code == "UNRESOLVED_MCP" and f.severity == "critical" for f in findings)


@pytest.mark.asyncio
async def test_unresolved_resource_knowledge_base():
    agent = AgentBinding(
        name="a1", role="executor", system_prompt="s", model_id="m1",
        knowledge_bases=["KB_GHOST"],
    )
    prop = _mk_proposal(agents=[agent])
    ws = {"knowledge_bases": [{"id": "KB_REAL"}]}
    findings = await proposal_scanner.scan(prop, workspace_ctx=ws)
    assert any(f.code == "UNRESOLVED_RESOURCE" and "knowledge base" in f.message for f in findings)


@pytest.mark.asyncio
async def test_unresolved_resource_data_source():
    agent = AgentBinding(
        name="a1", role="executor", system_prompt="s", model_id="m1",
        data_sources=["DS_GHOST"],
    )
    prop = _mk_proposal(agents=[agent])
    ws = {"data_sources": [{"id": "DS_REAL"}]}
    findings = await proposal_scanner.scan(prop, workspace_ctx=ws)
    assert any(f.code == "UNRESOLVED_RESOURCE" and "data source" in f.message for f in findings)


@pytest.mark.asyncio
async def test_missing_mandatory_guardrail_warns():
    agent = AgentBinding(
        name="a1", role="executor", system_prompt="s", model_id="m1",
        guardrails=["G_OPTIONAL"],  # does not include the mandatory one
    )
    prop = _mk_proposal(agents=[agent])
    ws = {
        "guardrails": [
            {"id": "G_MANDATORY", "is_mandatory": True},
            {"id": "G_OPTIONAL", "is_mandatory": False},
        ],
    }
    findings = await proposal_scanner.scan(prop, workspace_ctx=ws)
    mg = [f for f in findings if f.code == "MISSING_GUARDRAIL"]
    assert mg, "expected a MISSING_GUARDRAIL finding"
    assert mg[0].severity == "warn"


@pytest.mark.asyncio
async def test_mandatory_guardrail_present_no_warning():
    agent = AgentBinding(
        name="a1", role="executor", system_prompt="s", model_id="m1",
        guardrails=["G_MANDATORY"],
    )
    prop = _mk_proposal(agents=[agent])
    ws = {"guardrails": [{"id": "G_MANDATORY", "is_mandatory": True}]}
    findings = await proposal_scanner.scan(prop, workspace_ctx=ws)
    assert not any(f.code == "MISSING_GUARDRAIL" for f in findings)


@pytest.mark.asyncio
async def test_cost_over_budget_warns():
    prop = _mk_proposal(monthly_cost=500.0)
    ws = {"monthly_budget_usd": 100.0}
    findings = await proposal_scanner.scan(prop, workspace_ctx=ws)
    over = [f for f in findings if f.code == "COST_OVER_BUDGET"]
    assert over and over[0].severity == "warn"


@pytest.mark.asyncio
async def test_cost_within_budget_no_warning():
    prop = _mk_proposal(monthly_cost=50.0)
    ws = {"monthly_budget_usd": 100.0}
    findings = await proposal_scanner.scan(prop, workspace_ctx=ws)
    assert not any(f.code == "COST_OVER_BUDGET" for f in findings)


@pytest.mark.asyncio
async def test_model_not_allowed_warns():
    agent = AgentBinding(
        name="a1", role="executor", system_prompt="s",
        model_id="anthropic.claude-opus-4-6-v1",
    )
    prop = _mk_proposal(agents=[agent])
    ws = {"allowed_models": ["anthropic.claude-sonnet-4-6-v1"]}
    findings = await proposal_scanner.scan(prop, workspace_ctx=ws)
    m = [f for f in findings if f.code == "MODEL_NOT_ALLOWED"]
    assert m and m[0].severity == "warn"


@pytest.mark.asyncio
async def test_model_allowed_from_dict_entries():
    agent = AgentBinding(
        name="a1", role="executor", system_prompt="s",
        model_id="anthropic.claude-sonnet-4-6-v1",
    )
    prop = _mk_proposal(agents=[agent])
    ws = {"available_models": [{"model_id": "anthropic.claude-sonnet-4-6-v1"}]}
    findings = await proposal_scanner.scan(prop, workspace_ctx=ws)
    assert not any(f.code == "MODEL_NOT_ALLOWED" for f in findings)


@pytest.mark.asyncio
async def test_skill_overload_is_info():
    skills = [f"s{i}" for i in range(16)]
    agent = AgentBinding(
        name="a1", role="executor", system_prompt="s", model_id="m1",
        skills=skills,
    )
    prop = _mk_proposal(agents=[agent])
    ws = {"bound_skills": [{"id": s} for s in skills]}  # resolved so no UNRESOLVED_SKILL
    findings = await proposal_scanner.scan(prop, workspace_ctx=ws)
    overloaded = [f for f in findings if f.code == "SKILL_OVERLOAD"]
    assert overloaded and overloaded[0].severity == "info"


@pytest.mark.asyncio
async def test_has_critical_helper():
    from app.schemas.proposals import ScanFinding
    crit = [ScanFinding(severity="critical", code="X", message="m", path="p")]
    warn = [ScanFinding(severity="warn", code="Y", message="m", path="p")]
    assert proposal_scanner.has_critical(crit) is True
    assert proposal_scanner.has_critical(warn) is False
