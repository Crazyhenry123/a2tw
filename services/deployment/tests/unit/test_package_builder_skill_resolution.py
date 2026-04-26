"""Skill resolution: Phase 1 authorization behavior end-to-end via PackageBuilder.

Every approved skill ref that survives the authorization join lands as a real
SKILL.md (populated from definition.prompt_template for md skills, or a
gateway-target stub for lambda/mcp). Unauthorized skill refs cause the build
to fail loudly in strict mode — no more silent "Unresolved" stubs.
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest

SERVICE_ROOT = Path(__file__).resolve().parents[2]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from app.services.package_builder import PackageBuilder  # noqa: E402
from app.services.skill_resolver import (  # noqa: E402
    PackageBuildError,
    SkillFailureReason,
)
from tests.conftest import FakeS3Client, FakeSession  # noqa: E402


WORKSPACE_ID = "00000000-0000-0000-0000-00000000a001"
DEPT = "Engineering"


def _proposal_with_skill(skill_id: str) -> dict:
    return {
        "schema_version": "v2",
        "id": str(uuid.uuid4()),
        "workspace_id": WORKSPACE_ID,
        "agents": [{
            "name": "agent1",
            "role": "executor",
            "system_prompt": "You are agent1.",
            "model_id": "us.anthropic.claude-sonnet-4-6-v1",
            "skills": [skill_id],
            "mcp_servers": [],
            "knowledge_bases": [],
            "data_sources": [],
            "guardrails": [],
            "memory_config": {},
            "tools": [],
        }],
        "topology": {"type": "single", "entry_agent": "agent1", "connections": []},
        "runtime_config": {},
        "policies": [],
        "resource_estimate": {},
        "status": "confirmed",
    }


def _dept_row() -> list[dict]:
    return [{"department": DEPT}]


def _authorized_md_skill(skill_id: str, prompt_template: str) -> list[dict]:
    return [{
        "id": skill_id,
        "name": "web_search",
        "status": "approved",
        "skill_type": "knowledge_retrieval",
        "version_id": "v1",
        "version_number": 1,
        "definition": {"prompt_template": prompt_template},
        "input_schema": {},
        "output_schema": {},
        "approved": True,
        "selected_in_dept": True,
        "selection_id": "sel-1",
    }]


def _authorized_lambda_skill(skill_id: str, s3_key: str) -> list[dict]:
    return [{
        "id": skill_id,
        "name": "web_search",
        "status": "approved",
        "skill_type": "code_execution",
        "version_id": "v1",
        "version_number": 1,
        "definition": {"code_artifact_s3_key": s3_key},
        "input_schema": {},
        "output_schema": {},
        "approved": True,
        "selected_in_dept": True,
        "selection_id": "sel-1",
    }]


# ── Happy path: authorized md skill → real SKILL.md body ─────────────


@pytest.mark.asyncio
async def test_authorized_md_skill_emits_real_prompt_template():
    skill_id = str(uuid.uuid4())
    fake_s3 = FakeS3Client()
    session = FakeSession({
        "FROM workspaces.workspaces": _dept_row(),
        "FROM skills.skills s": _authorized_md_skill(
            skill_id,
            # Phase 3/4: SKILL.md must carry Claude-style frontmatter
            # or the CodeValidator rejects it at build time.
            "---\n"
            "name: web_search\n"
            "description: Searches the web for up-to-date information.\n"
            "---\n"
            "# Web Search\n\nSearch the web for up-to-date information.",
        ),
    })

    def factory():
        return session

    builder = PackageBuilder(fake_s3, factory, bucket="test-bucket")
    pkg = await builder.build(proposal=_proposal_with_skill(skill_id))

    md = pkg.file_by_path(f"artifacts/skills/{skill_id}/SKILL.md")
    assert md is not None
    # The point of Phase 1: real content, not a one-line header.
    assert b"Search the web for up-to-date information" in md.content
    assert b"Unresolved" not in md.content

    sources = pkg.manifest["sources"]["skills"]
    assert any(
        s["id"] == skill_id and s["resolved"] is True and s["kind"] == "md"
        for s in sources
    )
    assert "skill_authorization_errors" not in pkg.manifest


# ── Happy path: lambda skill → S3 code.zip materialized ──────────────


@pytest.mark.asyncio
async def test_authorized_lambda_skill_pulls_code_zip_from_s3():
    skill_id = str(uuid.uuid4())
    s3_key = f"skills/{skill_id}/v1/code.zip"
    zip_blob = b"PK\x03\x04fake-zip-bytes"
    fake_s3 = FakeS3Client({("test-bucket", s3_key): zip_blob})

    session = FakeSession({
        "FROM workspaces.workspaces": _dept_row(),
        "FROM skills.skills s": _authorized_lambda_skill(skill_id, s3_key),
    })

    def factory():
        return session

    builder = PackageBuilder(fake_s3, factory, bucket="test-bucket")
    pkg = await builder.build(proposal=_proposal_with_skill(skill_id))

    zip_file = pkg.file_by_path(f"artifacts/skills/{skill_id}/code.zip")
    assert zip_file is not None
    assert zip_file.content == zip_blob

    sources = pkg.manifest["sources"]["skills"]
    assert any(
        s["id"] == skill_id and s["s3_key"] == s3_key and s["kind"] == "lambda"
        for s in sources
    )


# ── Strict mode: unauthorized skill raises, nothing lands ────────────


@pytest.mark.asyncio
async def test_slug_skill_ref_raises_package_build_error_strict():
    """Slug references (legacy proposals) fail the Phase 1 gate hard."""
    fake_s3 = FakeS3Client()
    session = FakeSession({"FROM workspaces.workspaces": _dept_row()})

    def factory():
        return session

    builder = PackageBuilder(fake_s3, factory, bucket="test-bucket")
    with pytest.raises(PackageBuildError) as exc_info:
        await builder.build(proposal=_proposal_with_skill("pdf"))

    assert len(exc_info.value.errors) == 1
    assert exc_info.value.errors[0].reason == SkillFailureReason.NOT_UUID


@pytest.mark.asyncio
async def test_unknown_uuid_skill_raises_package_build_error_strict():
    """UUID-shaped ref with no row in skills.skills → NOT_FOUND, hard fail."""
    fake_s3 = FakeS3Client()
    session = FakeSession({"FROM workspaces.workspaces": _dept_row()})

    def factory():
        return session

    builder = PackageBuilder(fake_s3, factory, bucket="test-bucket")
    with pytest.raises(PackageBuildError) as exc_info:
        await builder.build(proposal=_proposal_with_skill(str(uuid.uuid4())))

    assert exc_info.value.errors[0].reason == SkillFailureReason.NOT_FOUND


# ── Scan mode (strict=False) surfaces errors without raising ─────────


@pytest.mark.asyncio
async def test_scan_mode_surfaces_errors_on_manifest():
    fake_s3 = FakeS3Client()
    session = FakeSession({"FROM workspaces.workspaces": _dept_row()})

    def factory():
        return session

    builder = PackageBuilder(fake_s3, factory, bucket="test-bucket")
    pkg = await builder.build(
        proposal=_proposal_with_skill("pdf"), strict=False,
    )

    errors = pkg.manifest.get("skill_authorization_errors")
    assert errors is not None and len(errors) == 1
    assert errors[0]["reason"] == "not_uuid"
    assert errors[0]["skill_ref"] == "pdf"
    assert errors[0]["agent_name"] == "agent1"
