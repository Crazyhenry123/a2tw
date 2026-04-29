# services/deployment/app/services/codebuild_runner.py
"""Run one CodeBuild job to completion and surface its outcome.

Single responsibility: start a build with the given overrides, poll until
terminal, raise a typed error on non-SUCCEEDED terminal statuses, raise
CodeBuildTimeout if the wait budget elapses. The caller owns all domain
logic (what to do with the artifact, how to persist status, etc).

Why this exists as its own module: the orchestrator's ``package`` step
was doing in-process zipping, S3 upload, retry, and DB updates all
inline. Extracting the CodeBuild call keeps the orchestrator readable
and lets us mock one thin seam in tests.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)

_TERMINAL_STATUSES = {"SUCCEEDED", "FAILED", "FAULT", "TIMED_OUT", "STOPPED"}


class CodeBuildError(Exception):
    """Base class for CodeBuildRunner errors."""


class CodeBuildFailed(CodeBuildError):
    """Build reached a terminal status other than SUCCEEDED."""

    def __init__(self, build_id: str, status: str, logs_url: str | None = None) -> None:
        self.build_id = build_id
        self.status = status
        self.logs_url = logs_url
        msg = f"CodeBuild {build_id} terminated {status}"
        if logs_url:
            msg += f" (logs: {logs_url})"
        super().__init__(msg)


class CodeBuildTimeout(CodeBuildError):
    """Build did not reach a terminal status within the wait budget."""

    def __init__(self, build_id: str, waited_s: int) -> None:
        self.build_id = build_id
        self.waited_s = waited_s
        super().__init__(f"CodeBuild {build_id} did not terminate within {waited_s}s")


@dataclass
class BuildOutcome:
    build_id: str
    status: str
    logs_url: str | None
    raw: dict[str, Any]


class CodeBuildRunner:
    """Run a single CodeBuild project build with overrides, poll to completion."""

    def __init__(self, client: Any, poll_interval_s: float = 5.0) -> None:
        self._cb = client
        self._poll = poll_interval_s

    async def run_to_completion(
        self,
        *,
        project_name: str,
        source_bucket: str,
        source_key: str,
        env_overrides: list[dict[str, str]],
        artifacts_override_name: str,
        max_wait_s: int = 600,
    ) -> BuildOutcome:
        """Kick off the build and block until it terminates.

        The artifactsOverride name is the *output key* under the
        project's configured artifact prefix — the orchestrator relies
        on this being deterministic per-deployment so the deploy step
        can point AgentCore at the produced zip without listing S3.
        """
        start_resp = await self._call(
            self._cb.start_build,
            projectName=project_name,
            sourceLocationOverride=f"{source_bucket}/{source_key}",
            sourceTypeOverride="S3",
            environmentVariablesOverride=env_overrides,
            artifactsOverride={
                "type": "S3",
                "name": artifacts_override_name,
                "packaging": "ZIP",
                "overrideArtifactName": True,
            },
        )
        build_id = start_resp["build"]["id"]
        logger.info("Started CodeBuild %s (project=%s)", build_id, project_name)

        elapsed = 0
        while True:
            resp = await self._call(self._cb.batch_get_builds, ids=[build_id])
            builds = resp.get("builds") or []
            if not builds:
                # boto3 may return an empty list transiently right after start_build.
                if elapsed >= max_wait_s:
                    raise CodeBuildTimeout(build_id, elapsed)
                await asyncio.sleep(self._poll)
                elapsed += int(self._poll)
                continue

            build = builds[0]
            status = build.get("buildStatus", "UNKNOWN")
            if status in _TERMINAL_STATUSES:
                logs_url = (build.get("logs") or {}).get("deepLink")
                if status != "SUCCEEDED":
                    raise CodeBuildFailed(build_id, status, logs_url)
                return BuildOutcome(
                    build_id=build_id, status=status, logs_url=logs_url, raw=build,
                )

            if elapsed >= max_wait_s:
                raise CodeBuildTimeout(build_id, elapsed)
            await asyncio.sleep(self._poll)
            elapsed += int(self._poll)

    async def _call(self, fn: Any, **kwargs: Any) -> Any:
        """Run a blocking boto3 call off the event loop."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: fn(**kwargs))
