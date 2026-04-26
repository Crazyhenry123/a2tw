"""Unit tests for PackageBuilder.build().

Verifies the materialized S3 layout + manifest contract against a fixture
ProposalV2 with 3 agents, multiple bindings, and inline + DB policies.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

# Make the deployment service importable when the test is run from repo root
SERVICE_ROOT = Path(__file__).resolve().parents[2]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from app.services.package_builder import PackageBuilder  # noqa: E402


EXPECTED_CONFIG_FILES = {
    "configs/runtime.json",
    "configs/gateway.json",
    "configs/memory.json",
    "configs/policy.cedar",
    "configs/guardrails.json",
    "configs/resources.json",
}

EXPECTED_DOC_FILES = {
    "README.md",
    "docs/architecture.md",
    "docs/agent_cards.md",
    "docs/deployment_plan.md",
}


@pytest.mark.asyncio
async def test_build_produces_all_required_files(
    sample_proposal_v2, fake_s3, fake_session_factory,
):
    factory, session = fake_session_factory({
        "skills.skills": [],
        "mobs.mob_mcp_servers": [],
        "data_sources.data_sources": [],
        "harness.cedar_policies": [],
        "guardrails.guardrail_configs": [],
    })
    builder = PackageBuilder(
        s3_client=fake_s3,
        session_factory=factory,
        bucket="test-bucket",
        region="us-east-1",
    )
    pkg = await builder.build(proposal=sample_proposal_v2)

    paths = {f.path for f in pkg.files}

    # All static configs + docs present
    assert EXPECTED_CONFIG_FILES <= paths
    assert EXPECTED_DOC_FILES <= paths
    assert "manifest.json" in paths
    assert "src/entry_point.py" in paths

    # One file per agent
    agent_names = [a["name"] for a in sample_proposal_v2["agents"]]
    for name in agent_names:
        assert f"src/agents/{name}.py" in paths, f"missing agent file {name}"


@pytest.mark.asyncio
async def test_manifest_shape_and_content_hash(
    sample_proposal_v2, fake_s3, fake_session_factory,
):
    factory, _ = fake_session_factory()
    builder = PackageBuilder(fake_s3, factory, bucket="test-bucket")
    pkg = await builder.build(proposal=sample_proposal_v2)

    m = pkg.manifest
    assert m["pkg_id"] == pkg.pkg_id
    assert m["proposal_id"] == sample_proposal_v2["id"]
    assert m["workspace_id"] == sample_proposal_v2["workspace_id"]
    assert m["schema_version"] == "v2"
    assert m["content_hash"].startswith("sha256:")
    assert m["deployment_plan"]["estimated_cost_per_invocation_usd"] == 0.042

    # Every file in the package has a manifest entry
    file_paths = {f.path for f in pkg.files}
    manifest_paths = {f["path"] for f in m["files"]}
    # manifest.json itself is in the files list
    assert manifest_paths == file_paths

    # All checksums are sha256:<hex>
    for entry in m["files"]:
        assert entry["checksum"].startswith("sha256:")
        assert len(entry["checksum"]) == len("sha256:") + 64


@pytest.mark.asyncio
async def test_s3_layout_uses_packages_prefix(
    sample_proposal_v2, fake_s3, fake_session_factory,
):
    factory, _ = fake_session_factory()
    builder = PackageBuilder(fake_s3, factory, bucket="test-bucket")
    pkg = await builder.build(proposal=sample_proposal_v2)

    assert pkg.s3_prefix == f"s3://test-bucket/packages/{pkg.pkg_id}/"

    # Every file was uploaded to the right key
    expected_keys = {f"packages/{pkg.pkg_id}/{f.path}" for f in pkg.files}
    actual_keys = {call["Key"] for call in fake_s3.put_calls}
    assert expected_keys == actual_keys


@pytest.mark.asyncio
async def test_runtime_config_has_create_agent_runtime_params(
    sample_proposal_v2, fake_s3, fake_session_factory,
):
    factory, _ = fake_session_factory()
    builder = PackageBuilder(fake_s3, factory, bucket="test-bucket")
    pkg = await builder.build(proposal=sample_proposal_v2)

    runtime_file = pkg.file_by_path("configs/runtime.json")
    rc = json.loads(runtime_file.content)
    assert rc["agentRuntimeName"].startswith("a2tw-rt-")
    assert rc["networkConfiguration"]["networkMode"] == "PUBLIC"
    assert rc["timeoutSeconds"] == 900
    assert rc["maxConcurrentSessions"] == 20
    assert rc["environmentVariables"]["LOG_LEVEL"] == "INFO"
    assert rc["entrypoint"] == "src/entry_point.py"


@pytest.mark.asyncio
async def test_gateway_config_lists_mcp_targets(
    sample_proposal_v2, fake_s3, fake_session_factory,
):
    factory, _ = fake_session_factory()
    builder = PackageBuilder(fake_s3, factory, bucket="test-bucket")
    pkg = await builder.build(proposal=sample_proposal_v2)

    gw = json.loads(pkg.file_by_path("configs/gateway.json").content)
    assert gw["gatewayName"].startswith("a2tw-gw-")
    target_ids = {t["id"] for t in gw["targets"]}
    assert "mcp-xyz" in target_ids


@pytest.mark.asyncio
async def test_guardrails_per_agent_mapping(
    sample_proposal_v2, fake_s3, fake_session_factory,
):
    factory, _ = fake_session_factory()
    builder = PackageBuilder(fake_s3, factory, bucket="test-bucket")
    pkg = await builder.build(proposal=sample_proposal_v2)

    grs = json.loads(pkg.file_by_path("configs/guardrails.json").content)
    bindings = grs["agent_bindings"]
    assert bindings["researcher"] == ["gr-789"]
    assert bindings["writer"] == ["gr-789"]
    assert bindings["coordinator"] == []


@pytest.mark.asyncio
async def test_resources_json_contains_kb_and_data_source_refs(
    sample_proposal_v2, fake_s3, fake_session_factory,
):
    factory, _ = fake_session_factory()
    builder = PackageBuilder(fake_s3, factory, bucket="test-bucket")
    pkg = await builder.build(proposal=sample_proposal_v2)

    res = json.loads(pkg.file_by_path("configs/resources.json").content)
    assert {r["id"] for r in res["knowledge_bases"]} == {"kb-123"}
    assert {r["id"] for r in res["data_sources"]} == {"ds-456"}


@pytest.mark.asyncio
async def test_entry_point_imports_each_agent_module(
    sample_proposal_v2, fake_s3, fake_session_factory,
):
    factory, _ = fake_session_factory()
    builder = PackageBuilder(fake_s3, factory, bucket="test-bucket")
    pkg = await builder.build(proposal=sample_proposal_v2)

    code = pkg.file_by_path("src/entry_point.py").content.decode()
    for name in ("researcher", "writer", "coordinator"):
        assert f"from src.agents.{name} import" in code
    assert 'TOPOLOGY = "supervisor_executor"' in code
    assert 'ENTRY_AGENT = "coordinator"' in code


@pytest.mark.asyncio
async def test_mcp_artifact_contains_no_raw_secrets(
    sample_proposal_v2, fake_s3, fake_session_factory,
):
    factory, _ = fake_session_factory()
    builder = PackageBuilder(fake_s3, factory, bucket="test-bucket")
    pkg = await builder.build(proposal=sample_proposal_v2)

    mcp_file = pkg.file_by_path("artifacts/mcps/mcp-xyz.json")
    assert mcp_file is not None
    cfg = json.loads(mcp_file.content)
    # Secrets are referenced by env-var name, never inlined
    assert isinstance(cfg["secrets_ref"], list)
    assert all(ref.startswith("A2TW_MCP_") for ref in cfg["secrets_ref"])
    assert "api_key" not in json.dumps(cfg).lower()
    assert "token" not in cfg or isinstance(cfg.get("token"), list)


@pytest.mark.asyncio
async def test_build_with_no_bucket_skips_upload(
    sample_proposal_v2, fake_s3, fake_session_factory,
):
    factory, _ = fake_session_factory()
    builder = PackageBuilder(s3_client=fake_s3, session_factory=factory, bucket="")
    pkg = await builder.build(proposal=sample_proposal_v2)

    assert pkg.s3_prefix == f"packages/{pkg.pkg_id}/"
    assert fake_s3.put_calls == []
