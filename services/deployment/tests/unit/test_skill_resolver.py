"""Direct unit tests for SkillResolver — each SkillFailureReason covered.

Package-builder integration behavior lives in
test_package_builder_skill_resolution.py; this file keeps the resolver's
own contract under test without booting a builder.
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest

SERVICE_ROOT = Path(__file__).resolve().parents[2]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from app.services.skill_resolver import (  # noqa: E402
    SkillFailureReason,
    SkillResolver,
)
from tests.conftest import FakeSession  # noqa: E402


WORKSPACE_ID = "00000000-0000-0000-0000-00000000b001"
DEPT = "Engineering"


def _dept_row() -> list[dict]:
    return [{"department": DEPT}]


def _row(
    sid: str,
    *,
    name: str = "web_search",
    approved: bool = True,
    selected_in_dept: bool = True,
    skill_type: str = "knowledge_retrieval",
    definition: dict | None = None,
) -> dict:
    return {
        "id": sid,
        "name": name,
        "status": "approved",
        "skill_type": skill_type,
        "version_id": "v1",
        "version_number": 1,
        "definition": definition or {"prompt_template": "body"},
        "input_schema": {},
        "output_schema": {},
        "approved": approved,
        "selected_in_dept": selected_in_dept,
        "selection_id": "sel-1" if selected_in_dept else None,
    }


# ── DEPT_UNKNOWN: workspace has no resolvable dept ───────────────────


@pytest.mark.asyncio
async def test_dept_unknown_short_circuits_all_refs():
    session = FakeSession({})  # no workspace→dept row; dept lookup returns None
    resolver = SkillResolver(session)
    sid = str(uuid.uuid4())

    result = await resolver.resolve(
        skill_refs_by_agent=[("agent1", [sid])],
        workspace_id=WORKSPACE_ID,
    )

    assert not result.ok
    assert result.resolved == []
    assert len(result.errors) == 1
    assert result.errors[0].reason == SkillFailureReason.DEPT_UNKNOWN


# ── NOT_UUID: slug ref short-circuits before any DB lookup ───────────


@pytest.mark.asyncio
async def test_slug_ref_not_in_catalog_returns_not_uuid_error():
    # Slug refs look up the global catalog + dept selections. When the
    # catalog has no matching rows (fixture returns []), the slugs can't
    # be authorized and surface as NOT_UUID errors — the hint tells the
    # dept admin how to enable them.
    session = FakeSession({"FROM workspaces.workspaces": _dept_row()})
    resolver = SkillResolver(session)

    result = await resolver.resolve(
        skill_refs_by_agent=[("author_agent", ["pdf", "docx"])],
        workspace_id=WORKSPACE_ID,
    )

    assert result.resolved == []
    assert len(result.errors) == 2
    for err in result.errors:
        assert err.reason == SkillFailureReason.NOT_UUID
        assert err.agent_name == "author_agent"


@pytest.mark.asyncio
async def test_slug_ref_authorized_via_catalog_resolves():
    # When the dept admin has enabled a skill slug via
    # department_resource_selections (catalog path), proposals emitting
    # that slug should resolve successfully — not fail as NOT_UUID.
    catalog_rows = [{
        "id": str(uuid.uuid4()),
        "resource_id": "pdf",
        "resource_name": "pdf",
        "description": "PDF skill",
        "category": "document",
        "status": "active",
        "source_metadata": {},
        "selected_in_dept": True,
    }]
    session = FakeSession({
        "FROM workspaces.workspaces": _dept_row(),
        "FROM governance.authorized_resources": catalog_rows,
    })
    resolver = SkillResolver(session)

    result = await resolver.resolve(
        skill_refs_by_agent=[("author_agent", ["pdf"])],
        workspace_id=WORKSPACE_ID,
    )

    assert result.ok
    assert len(result.resolved) == 1
    rs = result.resolved[0]
    assert rs.name == "pdf"
    assert rs.kind == "md"
    assert rs.skill_md  # synthesized from catalog metadata


@pytest.mark.asyncio
async def test_slug_ref_in_catalog_but_not_selected_fails():
    # Global catalog has the skill but dept admin hasn't enabled it.
    catalog_rows = [{
        "id": str(uuid.uuid4()),
        "resource_id": "frontend-design",
        "resource_name": "frontend-design",
        "description": "Design skill",
        "category": "creative",
        "status": "active",
        "source_metadata": {},
        "selected_in_dept": False,  # not enabled for dept
    }]
    session = FakeSession({
        "FROM workspaces.workspaces": _dept_row(),
        "FROM governance.authorized_resources": catalog_rows,
    })
    resolver = SkillResolver(session)

    result = await resolver.resolve(
        skill_refs_by_agent=[("author_agent", ["frontend-design"])],
        workspace_id=WORKSPACE_ID,
    )

    assert result.resolved == []
    assert len(result.errors) == 1
    assert result.errors[0].reason == SkillFailureReason.NOT_UUID
    assert "dept admin must enable" in result.errors[0].hint


# ── NOT_FOUND: valid UUID shape but no row in skills.skills ──────────


@pytest.mark.asyncio
async def test_unknown_uuid_returns_not_found_error():
    session = FakeSession({"FROM workspaces.workspaces": _dept_row()})
    resolver = SkillResolver(session)
    sid = str(uuid.uuid4())

    result = await resolver.resolve(
        skill_refs_by_agent=[("a", [sid])],
        workspace_id=WORKSPACE_ID,
    )

    assert result.errors[0].reason == SkillFailureReason.NOT_FOUND
    assert sid in result.errors[0].hint


# ── NOT_APPROVED: skill exists but no approved record ────────────────


@pytest.mark.asyncio
async def test_pending_approval_returns_not_approved_error():
    sid = str(uuid.uuid4())
    session = FakeSession({
        "FROM workspaces.workspaces": _dept_row(),
        "FROM skills.skills s": [_row(sid, approved=False)],
    })
    resolver = SkillResolver(session)

    result = await resolver.resolve(
        skill_refs_by_agent=[("a", [sid])],
        workspace_id=WORKSPACE_ID,
    )

    assert result.errors[0].reason == SkillFailureReason.NOT_APPROVED


# ── INCOMPLETE_DEFINITION: authorized but prompt_template empty ──────


@pytest.mark.asyncio
async def test_authorized_md_skill_with_empty_prompt_returns_incomplete_error():
    """The gate lets an authorized skill through; an empty prompt body
    is still a blocker — the agent would have nothing to load. The
    repair persona can't fix this; error surfaces for dept-admin action.
    """
    sid = str(uuid.uuid4())
    session = FakeSession({
        "FROM workspaces.workspaces": _dept_row(),
        "FROM skills.skills s": [
            _row(sid, definition={"prompt_template": "   "}),
        ],
    })
    resolver = SkillResolver(session)

    result = await resolver.resolve(
        skill_refs_by_agent=[("a", [sid])],
        workspace_id=WORKSPACE_ID,
    )

    assert result.resolved == []
    assert result.errors[0].reason == SkillFailureReason.INCOMPLETE_DEFINITION


# ── NOT_LIVE_IN_DEPT: approved but no dept selection ─────────────────


@pytest.mark.asyncio
async def test_approved_without_dept_selection_returns_not_live_error():
    sid = str(uuid.uuid4())
    session = FakeSession({
        "FROM workspaces.workspaces": _dept_row(),
        "FROM skills.skills s": [_row(sid, selected_in_dept=False)],
    })
    resolver = SkillResolver(session)

    result = await resolver.resolve(
        skill_refs_by_agent=[("a", [sid])],
        workspace_id=WORKSPACE_ID,
    )

    assert result.errors[0].reason == SkillFailureReason.NOT_LIVE_IN_DEPT


# ── Happy path: full authorization → resolved skill with kind/md body ─


@pytest.mark.asyncio
async def test_authorized_md_skill_resolves_with_prompt_body():
    sid = str(uuid.uuid4())
    body = "# Web Search\nUse this to search the web."
    session = FakeSession({
        "FROM workspaces.workspaces": _dept_row(),
        "FROM skills.skills s": [
            _row(sid, definition={"prompt_template": body}),
        ],
    })
    resolver = SkillResolver(session)

    result = await resolver.resolve(
        skill_refs_by_agent=[("a", [sid])],
        workspace_id=WORKSPACE_ID,
    )

    assert result.ok
    assert len(result.resolved) == 1
    rs = result.resolved[0]
    assert rs.id == sid
    assert rs.kind == "md"
    assert rs.skill_md == body
    # MD skills are inlined, not gateway-backed.
    assert rs.gateway_target_name is None


@pytest.mark.asyncio
async def test_authorized_lambda_skill_gets_gateway_target_name():
    sid = str(uuid.uuid4())
    s3_key = f"skills/{sid}/v1/code.zip"
    session = FakeSession({
        "FROM workspaces.workspaces": _dept_row(),
        "FROM skills.skills s": [
            _row(
                sid,
                skill_type="code_execution",
                definition={"code_artifact_s3_key": s3_key},
            ),
        ],
    })
    resolver = SkillResolver(session)

    result = await resolver.resolve(
        skill_refs_by_agent=[("a", [sid])],
        workspace_id=WORKSPACE_ID,
    )

    assert result.ok
    rs = result.resolved[0]
    assert rs.kind == "lambda"
    assert rs.code_artifact_s3_key == s3_key
    assert rs.gateway_target_name is not None
    assert rs.gateway_target_name.startswith("lambda_")


# ── Dedup: same skill referenced by two agents only resolved once ────


@pytest.mark.asyncio
async def test_duplicate_skill_ref_resolved_once():
    sid = str(uuid.uuid4())
    session = FakeSession({
        "FROM workspaces.workspaces": _dept_row(),
        "FROM skills.skills s": [_row(sid)],
    })
    resolver = SkillResolver(session)

    result = await resolver.resolve(
        skill_refs_by_agent=[("agent_a", [sid]), ("agent_b", [sid])],
        workspace_id=WORKSPACE_ID,
    )

    assert result.ok
    assert len(result.resolved) == 1


# ── Empty input short-circuits without dept lookup ───────────────────


@pytest.mark.asyncio
async def test_empty_skill_refs_returns_ok_without_db_call():
    session = FakeSession({})  # no queries expected
    resolver = SkillResolver(session)

    result = await resolver.resolve(
        skill_refs_by_agent=[("agent_a", [])],
        workspace_id=WORKSPACE_ID,
    )

    assert result.ok
    assert result.resolved == []
    # No SELECT was needed — we short-circuit before the dept lookup.
    assert not any("SELECT" in sql for sql, _ in session.executed)
