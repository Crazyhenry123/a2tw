# services/deployment/tests/unit/test_codebuild_runner.py
"""Unit tests for CodeBuildRunner — start + poll pattern over boto3 client."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.services.codebuild_runner import (
    CodeBuildRunner,
    CodeBuildFailed,
    CodeBuildTimeout,
    BuildOutcome,
)


@pytest.mark.asyncio
async def test_runner_succeeds_when_build_succeeds():
    client = MagicMock()
    client.start_build.return_value = {"build": {"id": "a2tw-runtime:abc"}}
    client.batch_get_builds.side_effect = [
        {"builds": [{"id": "a2tw-runtime:abc", "buildStatus": "IN_PROGRESS"}]},
        {"builds": [{"id": "a2tw-runtime:abc", "buildStatus": "SUCCEEDED"}]},
    ]
    runner = CodeBuildRunner(client=client, poll_interval_s=0)
    outcome = await runner.run_to_completion(
        project_name="p",
        source_bucket="b",
        source_key="src.zip",
        env_overrides=[{"name": "X", "value": "1"}],
        artifacts_override_name="out.zip",
        max_wait_s=30,
    )
    assert isinstance(outcome, BuildOutcome)
    assert outcome.build_id == "a2tw-runtime:abc"
    assert outcome.status == "SUCCEEDED"


@pytest.mark.asyncio
async def test_runner_raises_on_failed_status():
    client = MagicMock()
    client.start_build.return_value = {"build": {"id": "a2tw-runtime:def"}}
    client.batch_get_builds.return_value = {
        "builds": [{"id": "a2tw-runtime:def", "buildStatus": "FAILED"}]
    }
    runner = CodeBuildRunner(client=client, poll_interval_s=0)
    with pytest.raises(CodeBuildFailed) as exc:
        await runner.run_to_completion(
            project_name="p", source_bucket="b", source_key="s",
            env_overrides=[], artifacts_override_name="o.zip", max_wait_s=5,
        )
    assert "FAILED" in str(exc.value)
    assert exc.value.build_id == "a2tw-runtime:def"


@pytest.mark.asyncio
async def test_runner_times_out_if_build_never_terminates():
    client = MagicMock()
    client.start_build.return_value = {"build": {"id": "a2tw-runtime:xyz"}}
    client.batch_get_builds.return_value = {
        "builds": [{"id": "a2tw-runtime:xyz", "buildStatus": "IN_PROGRESS"}]
    }
    runner = CodeBuildRunner(client=client, poll_interval_s=0)
    with pytest.raises(CodeBuildTimeout):
        await runner.run_to_completion(
            project_name="p", source_bucket="b", source_key="s",
            env_overrides=[], artifacts_override_name="o.zip", max_wait_s=0,
        )


@pytest.mark.asyncio
async def test_runner_passes_overrides_to_start_build():
    client = MagicMock()
    client.start_build.return_value = {"build": {"id": "a2tw-runtime:one"}}
    client.batch_get_builds.return_value = {
        "builds": [{"id": "a2tw-runtime:one", "buildStatus": "SUCCEEDED"}]
    }
    runner = CodeBuildRunner(client=client, poll_interval_s=0)
    await runner.run_to_completion(
        project_name="my-proj",
        source_bucket="my-bucket",
        source_key="packages/pkg1/src.zip",
        env_overrides=[{"name": "DEPLOYMENT_ID", "value": "dep-1"}],
        artifacts_override_name="runtime-bundles/dep-1.zip",
        max_wait_s=30,
    )
    args = client.start_build.call_args.kwargs
    assert args["projectName"] == "my-proj"
    assert args["sourceLocationOverride"] == "my-bucket/packages/pkg1/src.zip"
    assert args["sourceTypeOverride"] == "S3"
    assert args["environmentVariablesOverride"] == [
        {"name": "DEPLOYMENT_ID", "value": "dep-1"}
    ]
    assert args["artifactsOverride"]["name"] == "runtime-bundles/dep-1.zip"
