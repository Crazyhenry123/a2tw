"""Unit tests for the new resource_analyzer fetches.

Uses a stub AsyncSession that captures the SQL issued and returns canned
mappings. This avoids requiring a real Postgres connection for unit tests
while still exercising the SQL surface and result-hydration logic.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.services import resource_analyzer


class _FakeResult:
    def __init__(self, rows: list[dict]):
        self._rows = rows

    def mappings(self):  # signature used by resource_analyzer
        class _M:
            def __init__(inner, rs):
                inner._rs = rs

            def __iter__(inner):
                return iter(inner._rs)

            def first(inner):
                return inner._rs[0] if inner._rs else None

        return _M(self._rows)


class _FakeSession:
    """Stub enough of AsyncSession for resource_analyzer's read helpers."""

    def __init__(self, handlers: list[tuple[str, list[dict] | Exception]]):
        # handlers is a list of (substring, rows-or-exception) — matched in order.
        self._handlers = list(handlers)
        self.executed_sql: list[str] = []

    async def execute(self, stmt, params: dict | None = None):  # noqa: ARG002
        sql = str(stmt)
        self.executed_sql.append(sql)
        for key, outcome in self._handlers:
            if key in sql:
                if isinstance(outcome, Exception):
                    raise outcome
                return _FakeResult(outcome)
        return _FakeResult([])


@pytest.mark.asyncio
async def test_list_workspace_mcp_servers_via_mobs():
    session = _FakeSession([
        ("mobs.mob_mcp_servers", [
            {"id": "mcp-1", "name": "github-mcp", "mob_id": "mob-a"},
            {"id": "mcp-1", "name": "github-mcp", "mob_id": "mob-b"},
            {"id": "mcp-2", "name": "slack-mcp", "mob_id": "mob-a"},
        ]),
        ("workspaces.workspace_mcp_servers", Exception("table missing")),  # tolerated
    ])
    result = await resource_analyzer.list_workspace_mcp_servers(session, "ws-1")
    ids = sorted(r["id"] for r in result)
    assert ids == ["mcp-1", "mcp-2"]
    mcp1 = next(r for r in result if r["id"] == "mcp-1")
    assert set(mcp1["mob_ids"]) == {"mob-a", "mob-b"}


@pytest.mark.asyncio
async def test_list_workspace_knowledge_bases():
    session = _FakeSession([
        ("workspace_knowledge_bases", [
            {"id": "kb-1", "created_at": "2026-01-01"},
            {"id": "kb-2", "created_at": "2026-01-02"},
        ]),
    ])
    out = await resource_analyzer.list_workspace_knowledge_bases(session, "ws-1")
    assert [r["id"] for r in out] == ["kb-1", "kb-2"]


@pytest.mark.asyncio
async def test_list_workspace_data_sources_decodes_source_config():
    session = _FakeSession([
        ("workspace_data_sources", [
            {
                "id": "ds-1", "name": "customer-data", "description": "d",
                "source_type": "s3_prefix",
                "source_config": json.dumps({"bucket": "b", "prefix": "p/"}),
                "discovered_resource_arn": "arn:aws:s3:::b/p",
                "region": "us-east-1", "status": "active",
            },
            {
                "id": "ds-2", "name": "orders", "description": "",
                "source_type": "dynamodb_table",
                "source_config": {"table_name": "orders"},
                "discovered_resource_arn": None, "region": "us-east-1", "status": "active",
            },
        ]),
    ])
    out = await resource_analyzer.list_workspace_data_sources(session, "ws-1")
    assert out[0]["source_config"] == {"bucket": "b", "prefix": "p/"}
    assert out[1]["source_config"] == {"table_name": "orders"}
    assert {r["source_type"] for r in out} == {"s3_prefix", "dynamodb_table"}


@pytest.mark.asyncio
async def test_list_workspace_guardrails_extracts_policy_types():
    session = _FakeSession([
        ("workspaces.workspaces", [{"user_id": "user-1"}]),
        ("guardrails.guardrail_configs", [
            {
                "id": "g1", "owner_id": "user-1", "owner_type": "organization",
                "scope_type": "input", "name": "PII",
                "rules": {"pii_filter": {}, "injection_filter": {}},
                "is_mandatory": True,
            },
            {
                "id": "g2", "owner_id": "user-1", "owner_type": "user",
                "scope_type": "output", "name": "ToneCheck",
                "rules": json.dumps({"toxicity": {}}), "is_mandatory": False,
            },
        ]),
    ])
    out = await resource_analyzer.list_workspace_guardrails(session, "ws-1")
    g1 = next(g for g in out if g["id"] == "g1")
    assert g1["is_mandatory"] is True
    assert set(g1["policy_types"]) == {"pii_filter", "injection_filter"}
    g2 = next(g for g in out if g["id"] == "g2")
    assert g2["policy_types"] == ["toxicity"]


@pytest.mark.asyncio
async def test_list_cedar_policies_combines_scopes():
    session = _FakeSession([
        ("identity.users", [{"department": "Engineering"}]),
        ("workspace_mobs", [{"mob_id": "mob-1"}, {"mob_id": "mob-2"}]),
        ("mob_members", [{"agent_id": "agent-1"}]),
        ("cedar_policies", [
            {
                "id": "p1", "guardrail_id": "g1", "cedar_text": "...",
                "scope_level": "organization", "scope_id": None,
                "version": 1, "status": "active",
                "policy_store_id": "ps", "agentcore_policy_id": None,
            },
        ]),
    ])
    out = await resource_analyzer.list_cedar_policies(session, "ws-1")
    assert len(out) == 1
    assert out[0]["scope_level"] == "organization"


@pytest.mark.asyncio
async def test_get_skill_detail_extracts_definition_fields():
    session = _FakeSession([
        ("skills.skill_versions", [{
            "id": "skill-1", "name": "summarize", "description": "d",
            "category": "analysis", "skill_type": "prompt", "status": "published",
            "version_number": 3,
            "definition": {
                "prompt_template": "# SKILL\nYou summarize...",
                "code_artifact_s3_key": "s3://bucket/key.zip",
                "api_config": {"method": "POST"},
            },
            "input_schema": {}, "output_schema": {},
        }]),
    ])
    detail = await resource_analyzer.get_skill_detail(session, "skill-1")
    assert detail is not None
    assert detail["skill_md"].startswith("# SKILL")
    assert detail["code_artifact_s3_key"] == "s3://bucket/key.zip"
    assert detail["api_config"] == {"method": "POST"}


@pytest.mark.asyncio
async def test_get_skill_detail_missing_returns_none():
    session = _FakeSession([("skills.skill_versions", [])])
    assert await resource_analyzer.get_skill_detail(session, "nope") is None


@pytest.mark.asyncio
async def test_list_workspace_guardrails_tolerates_missing_table():
    session = _FakeSession([
        ("workspaces.workspaces", Exception("boom")),
        ("guardrails.guardrail_configs", Exception("boom")),
    ])
    out = await resource_analyzer.list_workspace_guardrails(session, "ws-1")
    assert out == []
