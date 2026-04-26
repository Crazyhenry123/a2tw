"""Cedar policy compilation: inline + DB-backed IDs merge + dedupe."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

import pytest

SERVICE_ROOT = Path(__file__).resolve().parents[2]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from app.services.package_builder import PackageBuilder  # noqa: E402
from tests.conftest import FakeS3Client, FakeSession  # noqa: E402


INLINE_POLICY = 'permit(principal, action, resource) when { principal.tier == "gold" };'
DB_POLICY_ID = str(uuid.uuid4())
DB_POLICY_TEXT = 'forbid(principal, action == Action::"delete", resource);'


def _proposal(policies):
    return {
        "schema_version": "v2",
        "id": str(uuid.uuid4()),
        "workspace_id": str(uuid.uuid4()),
        "agents": [{
            "name": "agent1", "role": "executor", "system_prompt": "",
            "model_id": "m", "skills": [], "mcp_servers": [],
            "knowledge_bases": [], "data_sources": [], "guardrails": [],
            "memory_config": {}, "tools": [],
        }],
        "topology": {"type": "single", "entry_agent": "agent1", "connections": []},
        "runtime_config": {}, "policies": policies,
        "resource_estimate": {}, "status": "confirmed",
    }


def _build_session():
    return FakeSession({
        "harness.cedar_policies": [{
            "id": DB_POLICY_ID,
            "cedar_text": DB_POLICY_TEXT,
            "status": "active",
            "version": 1,
        }],
    })


@pytest.mark.asyncio
async def test_inline_policy_passes_through():
    session = _build_session()
    builder = PackageBuilder(FakeS3Client(), lambda: session, bucket="b")
    pkg = await builder.build(proposal=_proposal([INLINE_POLICY]))
    cedar = pkg.file_by_path("configs/policy.cedar").content.decode()
    assert INLINE_POLICY in cedar


@pytest.mark.asyncio
async def test_db_policy_id_resolved_to_text():
    session = _build_session()
    builder = PackageBuilder(FakeS3Client(), lambda: session, bucket="b")
    pkg = await builder.build(proposal=_proposal([DB_POLICY_ID]))
    cedar = pkg.file_by_path("configs/policy.cedar").content.decode()
    assert DB_POLICY_TEXT in cedar

    refs = pkg.manifest["sources"]["policies"]
    assert any(r.get("source") == "db" and r.get("id") == DB_POLICY_ID for r in refs)


@pytest.mark.asyncio
async def test_policies_merged_and_deduped():
    session = _build_session()
    builder = PackageBuilder(FakeS3Client(), lambda: session, bucket="b")
    # Include the inline text twice + a DB id
    pkg = await builder.build(proposal=_proposal([INLINE_POLICY, INLINE_POLICY, DB_POLICY_ID]))
    cedar = pkg.file_by_path("configs/policy.cedar").content.decode()
    # Inline appears exactly once (deduped)
    assert cedar.count(INLINE_POLICY) == 1
    # DB policy also present
    assert DB_POLICY_TEXT in cedar


@pytest.mark.asyncio
async def test_empty_policies_writes_placeholder():
    session = _build_session()
    builder = PackageBuilder(FakeS3Client(), lambda: session, bucket="b")
    pkg = await builder.build(proposal=_proposal([]))
    cedar = pkg.file_by_path("configs/policy.cedar").content.decode()
    assert "No Cedar policies" in cedar
