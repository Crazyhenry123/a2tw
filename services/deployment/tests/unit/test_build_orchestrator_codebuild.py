"""Unit tests for the rewritten package step — CodeBuild-backed."""
from __future__ import annotations

import io
import json
import zipfile
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.build_orchestrator import DeploymentOrchestrator


@pytest.fixture
def fake_session():
    s = MagicMock()
    s.execute = AsyncMock(return_value=MagicMock(mappings=lambda: MagicMock(first=lambda: None)))
    s.commit = AsyncMock()
    return s


@pytest.fixture
def record():
    return {
        "id": "dep-1",
        "workspace_id": "ws-1",
        "proposal_id": "prop-1",
        "user_id": "user-1",
        "pkg_id": "pkg-1",
        "agentcore_resources": {},
        "current_step": "package",
    }


@pytest.mark.asyncio
async def test_package_step_uploads_src_zip_and_starts_codebuild(fake_session, record):
    """The package step should: put_object a src.zip to the packages prefix,
    then start a CodeBuild job with the right overrides, then record the
    output key on agentcore_resources."""
    orch = DeploymentOrchestrator(session=fake_session, region="us-east-1")

    # Stub the dependencies.
    orch._fetch_signed_package_files = AsyncMock(return_value={
        "src/entry_point.py": b"# stub entry",
        "configs/agent.yaml": b"k: v",
    })
    orch._cb_runner = MagicMock()
    orch._cb_runner.run_to_completion = AsyncMock(return_value=MagicMock(
        build_id="b-1", status="SUCCEEDED", logs_url="https://logs",
    ))
    orch._put_s3_object = AsyncMock()

    with patch("app.services.build_orchestrator.settings") as s:
        s.deployment_artifacts_bucket = "my-bucket"
        s.agent_runtime_codebuild_project = "a2tw-agent-runtime-build"
        s.agent_runtime_bundles_prefix = "runtime-bundles"
        await orch._step_package(record)

    # src.zip was uploaded to the packages prefix.
    put_calls = orch._put_s3_object.await_args_list
    assert any(
        c.kwargs.get("key", c.args[1] if len(c.args) > 1 else "")
        .endswith("packages/pkg-1/src.zip")
        for c in put_calls
    )

    # CodeBuild was invoked with the right project + source + artifact name.
    cb_args = orch._cb_runner.run_to_completion.await_args.kwargs
    assert cb_args["project_name"] == "a2tw-agent-runtime-build"
    assert cb_args["source_bucket"] == "my-bucket"
    assert cb_args["source_key"] == "packages/pkg-1/src.zip"
    assert cb_args["artifacts_override_name"] == "runtime-bundles/dep-1.zip"
    env = {e["name"]: e["value"] for e in cb_args["env_overrides"]}
    assert env["DEPLOYMENT_ID"] == "dep-1"
    assert env["PKG_ID"] == "pkg-1"

    # Recorded on the deployment record.
    assert record["agentcore_resources"]["artifact_s3_key"] == "runtime-bundles/dep-1.zip"
    assert record["agentcore_resources"]["codebuild_build_id"] == "b-1"


@pytest.mark.asyncio
async def test_package_step_hard_fails_when_no_signed_package(fake_session, record):
    """If the PackageBuilder never emitted a signed package, we must NOT
    fall back to the legacy packager — we must hard-fail the step."""
    orch = DeploymentOrchestrator(session=fake_session, region="us-east-1")
    orch._fetch_signed_package_files = AsyncMock(return_value={})
    orch._cb_runner = MagicMock()
    orch._cb_runner.run_to_completion = AsyncMock()

    with patch("app.services.build_orchestrator.settings") as s:
        s.deployment_artifacts_bucket = "my-bucket"
        s.agent_runtime_codebuild_project = "proj"
        s.agent_runtime_bundles_prefix = "runtime-bundles"
        with pytest.raises(ValueError, match="No signed package"):
            await orch._step_package(record)

    orch._cb_runner.run_to_completion.assert_not_called()


@pytest.mark.asyncio
async def test_src_zip_contains_requirements_and_runtime_source(fake_session, record):
    """The uploaded src.zip must contain a requirements.txt (so the
    buildspec can pip-install) and a vendored a2tw_runtime source tree
    (so the generated agent can import it at cold start)."""
    orch = DeploymentOrchestrator(session=fake_session, region="us-east-1")
    orch._fetch_signed_package_files = AsyncMock(return_value={
        "src/entry_point.py": b"# entry",
    })
    orch._cb_runner = MagicMock()
    orch._cb_runner.run_to_completion = AsyncMock(return_value=MagicMock(
        build_id="b", status="SUCCEEDED", logs_url=None,
    ))

    captured_body = {}

    async def fake_put(bucket, key, body):
        captured_body["body"] = body
        captured_body["key"] = key

    orch._put_s3_object = AsyncMock(side_effect=fake_put)

    with patch("app.services.build_orchestrator.settings") as s:
        s.deployment_artifacts_bucket = "my-bucket"
        s.agent_runtime_codebuild_project = "proj"
        s.agent_runtime_bundles_prefix = "runtime-bundles"
        await orch._step_package(record)

    zf = zipfile.ZipFile(io.BytesIO(captured_body["body"]))
    names = zf.namelist()
    assert "requirements.txt" in names
    assert "entry_point.py" in names  # flattened from src/entry_point.py
    assert any(n.startswith("a2tw_runtime/") for n in names), \
        f"a2tw_runtime source missing; got {names}"


@pytest.mark.asyncio
async def test_src_zip_contains_buildspec(fake_session, record):
    """The uploaded src.zip MUST contain buildspec.yml at the root — the
    CDK stack uses BuildSpec.fromSourceFilename('buildspec.yml'), so
    CodeBuild looks for that filename in the unzipped source. If the
    orchestrator doesn't inject it, every build fails."""
    orch = DeploymentOrchestrator(session=fake_session, region="us-east-1")
    orch._fetch_signed_package_files = AsyncMock(return_value={
        "src/entry_point.py": b"# entry",
    })
    orch._cb_runner = MagicMock()
    orch._cb_runner.run_to_completion = AsyncMock(return_value=MagicMock(
        build_id="b", status="SUCCEEDED", logs_url=None,
    ))

    captured_body = {}

    async def fake_put(bucket, key, body):
        captured_body["body"] = body
        captured_body["key"] = key

    orch._put_s3_object = AsyncMock(side_effect=fake_put)

    with patch("app.services.build_orchestrator.settings") as s:
        s.deployment_artifacts_bucket = "my-bucket"
        s.agent_runtime_codebuild_project = "proj"
        s.agent_runtime_bundles_prefix = "runtime-bundles"
        await orch._step_package(record)

    zf = zipfile.ZipFile(io.BytesIO(captured_body["body"]))
    names = zf.namelist()
    assert "buildspec.yml" in names, f"buildspec.yml missing from zip; got {names}"
    # Sanity: buildspec has the phases/build block the CDK stack depends on.
    body = zf.read("buildspec.yml").decode("utf-8")
    assert "pip install" in body
    assert "vendor" in body
