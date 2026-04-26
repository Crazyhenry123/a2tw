"""Tool Lambda builder — CodeBuild-per-tool deploy pipeline.

Consumes a ``tools.tool_code_artifacts`` row produced by Phase 3 and turns it
into a live AWS Lambda via CodeBuild. The CodeBuild project (`a2tw-tool-lambda-build`)
runs `codebuild/tool-lambda-buildspec.yml`, which:

  1. Downloads the artifact zip from S3
  2. Installs deps (pip or npm)
  3. Re-zips and uploads the built bundle
  4. Creates or updates the Lambda via AWS CLI
  5. Writes the Lambda ARN to a known S3 key

This module:
  * Inserts a row in ``tools.tool_lambda_deployments`` (status=pending)
  * Starts the build with the right env overrides
  * Exposes ``refresh_deployment(id)`` for polling / SSE streaming

Function name convention: ``a2tw-dept-tool-{tool_id}``. Enforced here — the
dept admin never picks a function name, which closes one injection vector
(they can't squat on another service's function name).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.aws_arn_guard import sanitize_aws_error, validate_org_arn
from app.config import settings

logger = logging.getLogger(__name__)

_BOTO_CONFIG = Config(
    retries={"max_attempts": 3, "mode": "adaptive"},
    connect_timeout=5,
    read_timeout=30,
)

ID_STATUS_PENDING = "pending"
ID_STATUS_BUILDING = "building"
ID_STATUS_DEPLOYING = "deploying"
ID_STATUS_SUCCEEDED = "succeeded"
ID_STATUS_FAILED = "failed"
ID_STATUS_CANCELLED = "cancelled"
# Keep aligned with tools.lambda_deploy_status enum in migration 020.

# Only runtimes we trust. Mirrors tool_code_artifacts.runtime CHECK + the
# buildspec's runtime-switch.
_ALLOWED_RUNTIMES = {
    "python3.11", "python3.12", "python3.13", "nodejs20.x", "nodejs22.x",
}
_LAMBDA_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# Lambda handler format (same regex as Phase 3's commit validator). Defense in
# depth: even though Phase 3 validates on commit, we re-validate on read so a
# DB-poisoned row can't inject shell payloads via CodeBuild env vars.
_LAMBDA_HANDLER_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]{0,254}\.[A-Za-z0-9_]+$")


class ToolLambdaBuildError(Exception):
    """User-safe build error. Message is surfaced to the API."""


def _lambda_function_name(tool_id: str) -> str:
    """Deterministic name: `a2tw-dept-tool-<tool_uuid>`. 64-char cap."""
    # tool_id is a UUID (36 chars with dashes); total = 15+36 = 51 — fits.
    name = f"a2tw-dept-tool-{tool_id}"
    if not _LAMBDA_NAME_RE.match(name):
        raise ToolLambdaBuildError(
            f"derived Lambda name {name!r} doesn't match AWS naming rules"
        )
    return name


def _validate_role_arn(role_arn: str) -> None:
    """Reject role ARNs outside the org account(s).

    Thin wrapper over the shared :func:`a2tw_common.aws_arn_guard.validate_org_arn`
    that also enforces the ARN is specifically an IAM role ARN. Keeping this
    wrapper local so the caller can raise ``ToolLambdaBuildError`` (mapped to
    HTTP 400 at the router) instead of a bare ValueError.
    """
    if not isinstance(role_arn, str) or not role_arn.startswith("arn:aws:iam::"):
        raise ToolLambdaBuildError("role_arn must be an IAM role ARN")
    try:
        validate_org_arn(role_arn, label="role_arn")
    except ValueError as e:
        raise ToolLambdaBuildError(str(e)) from e


class ToolLambdaBuilder:
    def __init__(
        self,
        session: AsyncSession,
        *,
        region: str | None = None,
        codebuild_client: Any | None = None,
        s3_client: Any | None = None,
    ) -> None:
        self.session = session
        self.region = region or settings.bedrock_region
        self._cb = codebuild_client or boto3.client(
            "codebuild", region_name=self.region, config=_BOTO_CONFIG
        )
        self._s3 = s3_client or boto3.client(
            "s3", region_name=self.region, config=_BOTO_CONFIG
        )

    # ------------------------------------------------------------------
    # run_in_executor wrapper — boto3 is sync
    # ------------------------------------------------------------------
    async def _run(self, fn, *args, **kwargs):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: fn(*args, **kwargs))

    # ------------------------------------------------------------------
    # Build trigger
    # ------------------------------------------------------------------
    async def start_build(
        self,
        *,
        tool_id: str,
        version_id: str,
        artifact_id: str,
        triggered_by: str,
        lambda_timeout_seconds: int = 30,
        lambda_memory_mb: int = 512,
        lambda_env: dict | None = None,
        execution_role_arn: str | None = None,
    ) -> dict:
        """Persist a deployment row and kick off CodeBuild.

        Returns the deployment dict including status='building' and build_id.
        The API layer is responsible for dept-scope checks before calling this.
        """
        # Resolve the artifact → runtime/handler/s3 location.
        art = (
            await self.session.execute(
                text(
                    "SELECT id, tool_id, runtime, handler, s3_bucket, s3_key"
                    " FROM tools.tool_code_artifacts WHERE id = :id"
                ),
                {"id": artifact_id},
            )
        ).mappings().first()
        if not art:
            raise ToolLambdaBuildError("artifact not found")
        if str(art["tool_id"]) != tool_id:
            # Paranoia: the caller must pass the artifact's own tool_id.
            raise ToolLambdaBuildError("artifact does not belong to this tool")
        if art["runtime"] not in _ALLOWED_RUNTIMES:
            raise ToolLambdaBuildError(f"unsupported runtime {art['runtime']!r}")
        if not _LAMBDA_HANDLER_RE.match(art["handler"] or ""):
            # Should have been caught at Phase 3 commit; reject loudly if we
            # see a malformed handler now (indicates DB poisoning or a bug).
            raise ToolLambdaBuildError(
                f"artifact handler {art['handler']!r} fails format validation"
            )

        role_arn = execution_role_arn or settings.tool_lambda_execution_role_arn
        if not role_arn:
            raise ToolLambdaBuildError(
                "no execution role configured; set A2TW_TOOL_LAMBDA_EXECUTION_ROLE_ARN"
            )
        _validate_role_arn(role_arn)

        output_bucket = settings.tool_lambda_build_output_bucket or settings.deployment_artifacts_bucket
        if not output_bucket:
            raise ToolLambdaBuildError(
                "no output bucket configured; set A2TW_TOOL_LAMBDA_BUILD_OUTPUT_BUCKET "
                "or A2TW_DEPLOYMENT_ARTIFACTS_BUCKET"
            )

        # Cap checks mirror migration 020's CHECK constraints — if these don't
        # match the API layer's Pydantic validators, DB will reject.
        if not (1 <= lambda_timeout_seconds <= 900):
            raise ToolLambdaBuildError("lambda_timeout_seconds must be in [1, 900]")
        if not (128 <= lambda_memory_mb <= 10240):
            raise ToolLambdaBuildError("lambda_memory_mb must be in [128, 10240]")

        env = dict(lambda_env or {})
        # Reject env var names that look like secrets UNLESS the value is an
        # AWS ARN (an ARN reference is the intended safe pattern for passing
        # Secrets Manager / Parameter Store pointers to Lambda). Names like
        # DB_SECRET_ARN=arn:aws:secretsmanager:... are allowed; plaintext
        # values matching the same name pattern are rejected.
        suspicious = [
            k for k, v in env.items()
            if k.upper().endswith(("_KEY", "_SECRET", "_PASSWORD", "_TOKEN"))
            and not (isinstance(v, str) and v.startswith("arn:"))
        ]
        if suspicious:
            raise ToolLambdaBuildError(
                f"env var names {suspicious} look like secrets; reference a "
                f"Secrets Manager / Parameter Store ARN instead of the plaintext value"
            )

        function_name = _lambda_function_name(tool_id)
        deployment_id = str(uuid.uuid4())
        output_prefix = f"tool-builds/{deployment_id}/"

        # Persist row BEFORE starting the build so a crashed StartBuild still
        # leaves a row we can retry/cancel from the UI.
        await self.session.execute(
            text(
                "INSERT INTO tools.tool_lambda_deployments"
                " (id, tool_id, version_id, artifact_id, codebuild_project_name,"
                "  lambda_function_name, lambda_execution_role_arn,"
                "  lambda_runtime, lambda_handler, lambda_timeout_seconds,"
                "  lambda_memory_mb, lambda_env, status, triggered_by)"
                " VALUES (:id, :tid, :vid, :aid, :cb, :fn, :role, :rt, :h,"
                "  :to, :mem, CAST(:env AS jsonb),"
                "  CAST('pending' AS tools.lambda_deploy_status), :by)"
            ),
            {
                "id": deployment_id,
                "tid": tool_id,
                "vid": version_id,
                "aid": artifact_id,
                "cb": settings.tool_lambda_codebuild_project,
                "fn": function_name,
                "role": role_arn,
                "rt": art["runtime"],
                "h": art["handler"],
                "to": lambda_timeout_seconds,
                "mem": lambda_memory_mb,
                "env": json.dumps(env),
                "by": triggered_by,
            },
        )
        await self.session.commit()

        env_overrides = [
            {"name": "DEPLOYMENT_ID", "value": deployment_id},
            {"name": "ARTIFACT_S3_BUCKET", "value": art["s3_bucket"]},
            {"name": "ARTIFACT_S3_KEY", "value": art["s3_key"]},
            {"name": "LAMBDA_FUNCTION_NAME", "value": function_name},
            {"name": "LAMBDA_RUNTIME", "value": art["runtime"]},
            {"name": "LAMBDA_HANDLER", "value": art["handler"]},
            {"name": "LAMBDA_ROLE_ARN", "value": role_arn},
            {"name": "LAMBDA_TIMEOUT", "value": str(lambda_timeout_seconds)},
            {"name": "LAMBDA_MEMORY_MB", "value": str(lambda_memory_mb)},
            {"name": "LAMBDA_ENV_JSON", "value": json.dumps(env)},
            {"name": "OUTPUT_BUCKET", "value": output_bucket},
            {"name": "OUTPUT_KEY_PREFIX", "value": output_prefix},
        ]

        try:
            resp = await self._run(
                self._cb.start_build,
                projectName=settings.tool_lambda_codebuild_project,
                environmentVariablesOverride=env_overrides,
                # Use artifact location override so the build sources the
                # dept-admin's zip instead of the project's default source.
                sourceLocationOverride=f"{art['s3_bucket']}/{art['s3_key']}",
                sourceTypeOverride="S3",
            )
        except ClientError as e:
            # Mark the row failed so the UI doesn't show a permanent 'pending'.
            await self.session.execute(
                text(
                    "UPDATE tools.tool_lambda_deployments"
                    " SET status = CAST('failed' AS tools.lambda_deploy_status),"
                    "     error_message = :msg"
                    " WHERE id = :id"
                ),
                {
                    "id": deployment_id,
                    "msg": f"StartBuild failed: {e.response.get('Error', {}).get('Code', 'ClientError')}: "
                           f"{sanitize_aws_error(e.response.get('Error', {}).get('Message', ''))}",
                },
            )
            await self.session.commit()
            raise ToolLambdaBuildError(
                f"CodeBuild StartBuild failed: "
                f"{e.response.get('Error', {}).get('Code', 'ClientError')}: "
                f"{sanitize_aws_error(e.response.get('Error', {}).get('Message', ''))}"
            ) from e

        build_id = resp["build"]["id"]
        await self.session.execute(
            text(
                "UPDATE tools.tool_lambda_deployments"
                " SET codebuild_build_id = :b,"
                "     status = CAST('building' AS tools.lambda_deploy_status)"
                " WHERE id = :id"
            ),
            {"id": deployment_id, "b": build_id},
        )
        await self.session.commit()

        return {
            "id": deployment_id,
            "tool_id": tool_id,
            "artifact_id": artifact_id,
            "lambda_function_name": function_name,
            "codebuild_build_id": build_id,
            "status": ID_STATUS_BUILDING,
        }

    # ------------------------------------------------------------------
    # Poll: sync Build status → DB
    # ------------------------------------------------------------------

    async def refresh_deployment(self, *, deployment_id: str) -> dict:
        """Query CodeBuild for the build's latest state and update the row."""
        row = (
            await self.session.execute(
                text(
                    "SELECT codebuild_build_id, lambda_function_name, status,"
                    " lambda_function_arn"
                    " FROM tools.tool_lambda_deployments WHERE id = :id"
                ),
                {"id": deployment_id},
            )
        ).mappings().first()
        if not row:
            raise ToolLambdaBuildError("deployment not found")
        build_id = row["codebuild_build_id"]
        if not build_id:
            return {"id": deployment_id, "status": row["status"]}

        try:
            resp = await self._run(self._cb.batch_get_builds, ids=[build_id])
        except ClientError as e:
            raise ToolLambdaBuildError(
                f"CodeBuild BatchGetBuilds failed: "
                f"{e.response.get('Error', {}).get('Code', 'ClientError')}: "
                f"{sanitize_aws_error(e.response.get('Error', {}).get('Message', ''))}"
            ) from e

        builds = resp.get("builds") or []
        if not builds:
            return {"id": deployment_id, "status": row["status"]}
        build = builds[0]
        cb_status = build.get("buildStatus", "IN_PROGRESS")
        # CodeBuild statuses: IN_PROGRESS, SUCCEEDED, FAILED, FAULT,
        # TIMED_OUT, STOPPED.
        new_status = _map_build_status(cb_status)

        # Tail CloudWatch logs (best-effort) for the UI.
        log_tail = _short_log_tail(build)

        # On success, read the function ARN the buildspec left for us and
        # also flip status → succeeded. We treat missing ARN as a failure.
        function_arn = row["lambda_function_arn"]
        error_message: str | None = None
        if new_status == ID_STATUS_SUCCEEDED:
            try:
                arn_bytes = await self._run(
                    self._s3.get_object,
                    Bucket=settings.tool_lambda_build_output_bucket or settings.deployment_artifacts_bucket,
                    Key=f"tool-builds/{deployment_id}/function_arn.txt",
                )
                function_arn = arn_bytes["Body"].read().decode("utf-8").strip() or function_arn
            except ClientError as e:
                logger.warning(
                    "Could not fetch function_arn.txt for deployment %s: %s",
                    deployment_id, e,
                )
                new_status = ID_STATUS_FAILED
                error_message = "build completed but function_arn was not recorded"

        await self.session.execute(
            text(
                "UPDATE tools.tool_lambda_deployments"
                " SET status = CAST(:st AS tools.lambda_deploy_status),"
                "     lambda_function_arn = :arn,"
                "     logs_tail = :logs,"
                "     error_message = COALESCE(:err, error_message),"
                "     deployed_at = CASE WHEN :st = 'succeeded' THEN NOW() ELSE deployed_at END"
                " WHERE id = :id"
            ),
            {
                "id": deployment_id,
                "st": new_status,
                "arn": function_arn,
                "logs": log_tail,
                "err": error_message,
            },
        )
        await self.session.commit()
        return {
            "id": deployment_id,
            "status": new_status,
            "lambda_function_arn": function_arn,
            "logs_tail": log_tail,
            "error_message": error_message,
        }


# ---------------------------------------------------------------------------
# Status mapping + helpers
# ---------------------------------------------------------------------------


_STATUS_MAP = {
    "IN_PROGRESS": ID_STATUS_BUILDING,
    "SUCCEEDED": ID_STATUS_SUCCEEDED,
    "FAILED": ID_STATUS_FAILED,
    "FAULT": ID_STATUS_FAILED,
    "TIMED_OUT": ID_STATUS_FAILED,
    "STOPPED": ID_STATUS_CANCELLED,
}


def _map_build_status(s: str) -> str:
    return _STATUS_MAP.get(s, ID_STATUS_BUILDING)


def _short_log_tail(build: dict) -> str | None:
    """Return a short string describing the build phases (cheap alternative to
    pulling full CloudWatch logs). Full log retrieval happens in Phase 5's
    playground flow if needed.
    """
    phases = build.get("phases") or []
    if not phases:
        return None
    tail: list[str] = []
    for p in phases[-6:]:
        name = p.get("phaseType", "?")
        status = p.get("phaseStatus", "-")
        dur = p.get("durationInSeconds", 0)
        tail.append(f"{name}:{status}:{dur}s")
        ctx = p.get("contexts") or []
        for c in ctx:
            msg = c.get("message")
            if msg:
                # Truncate per-line; the column is TEXT so no hard cap, but we
                # don't want megabytes here.
                tail.append(f"  - {msg[:200]}")
    return "\n".join(tail)[:4096]
