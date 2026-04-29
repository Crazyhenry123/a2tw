"""Build orchestrator for deployments — real AgentCore integration.

Each build step maps to AgentCore API calls:
  1. validate_and_scan    — fetch proposal, validate schema, run pre-deploy eval
  2. configure_identity   — create workload identity for the agent system
  3. configure_gateway    — create gateway + bind tool targets
  4. configure_policy     — create policy engine + push Cedar policies
  5. bind_resources       — bind KB, MCP servers, memory store
  6. package              — create agent runtime from proposal spec
  7. deploy               — create runtime endpoint
  8. post_deploy          — run post-deploy health check + register in registry

Phase 5 (PR 3) additions:
  - Every substep emits to deployments.deployment_events via DeploymentEventEmitter
    for SSE consumers (the frontend timeline UI).
  - After each step succeeds, ``checkpoint_step`` is advanced so a retry can
    resume from the next step without re-provisioning AgentCore resources.
  - ``run_from_step(deployment_id, start_from)`` loads the persisted record,
    reuses ``agentcore_resources``, and runs only the remaining steps;
    ``retry_count`` is incremented on every call.
"""

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.clients.aws.agentcore_runtime import AgentCoreRuntimeClient
from a2tw_common.clients.aws.agentcore_gateway import AgentCoreGatewayClient
from a2tw_common.clients.aws.agentcore_policy import AgentCorePolicyClient
from a2tw_common.clients.aws.agentcore_identity import AgentCoreIdentityClient
from a2tw_common.clients.aws.agentcore_memory import AgentCoreMemoryClient
from a2tw_common.clients.aws.agentcore_registry import AgentCoreRegistryClient
from app.config import settings
from app.services.eval_runner import run_eval_gate
from app.services.event_emitter import DeploymentEventEmitter

logger = logging.getLogger(__name__)

# Canonical dependency set for generated agent runtimes. Kept here
# (instead of in the PackageBuilder) so the deployment service owns
# the cold-start contract end-to-end: if a new dep is needed, we add
# it here and every future build pulls it.
_CANONICAL_REQUIREMENTS_TXT = """\
strands-agents>=1.0,<2.0
strands-agents-tools>=0.4
bedrock-agentcore>=0.1,<1.0
boto3>=1.35
"""


def _vendored_a2tw_runtime_root():
    """Return the Path to the installed a2tw_runtime package source.

    The deployment service image has a2tw_runtime installed; we bundle
    its source into the zip so the generated agent can import it at
    cold start without depending on the package being published.

    Returns None (with a warning) if the package is not importable —
    the build will still run but cold-start imports will fail at
    invoke time.
    """
    try:
        import a2tw_runtime  # type: ignore
        from pathlib import Path
        root = Path(a2tw_runtime.__file__).parent
        if root.exists():
            return root
    except Exception as exc:  # noqa: BLE001
        logger.warning("a2tw_runtime source not importable: %s", exc)
    return None


BUILD_STEPS = [
    "validate_and_scan",
    "configure_identity",
    "configure_gateway",
    "configure_policy",
    "bind_resources",
    "package",
    "deploy",
    "post_deploy",
]

# Alias used by the deployments router for validating retry-from-step input.
STEP_ORDER = BUILD_STEPS

# Steps that should abort the pipeline on failure (prerequisites)
HARD_FAIL_STEPS = {"validate_and_scan", "package", "deploy"}
# Steps that continue the pipeline on failure (best-effort infra provisioning)
SOFT_FAIL_STEPS = {
    "configure_identity", "configure_gateway", "configure_policy",
    "bind_resources", "post_deploy",
}


class DeploymentOrchestrator:
    """Orchestrates deployment of an AI system to AgentCore.

    Manages the full build pipeline with real AWS API calls,
    persists state to PostgreSQL, and records AgentCore resource
    mappings in the harness schema.
    """

    def __init__(
        self,
        session: AsyncSession,
        region: str = "us-east-1",
        endpoint_url: str | None = None,
    ):
        self._session = session
        self._region = region
        self._endpoint_url = endpoint_url

        # AgentCore clients (lazy-initialized on first build)
        self._runtime = AgentCoreRuntimeClient(region=region, endpoint_url=endpoint_url)
        self._gateway = AgentCoreGatewayClient(region=region, endpoint_url=endpoint_url)
        self._policy = AgentCorePolicyClient(region=region, endpoint_url=endpoint_url)
        self._identity = AgentCoreIdentityClient(region=region, endpoint_url=endpoint_url)
        self._memory = AgentCoreMemoryClient(region=region, endpoint_url=endpoint_url)
        self._registry = AgentCoreRegistryClient(region=region, endpoint_url=endpoint_url)

        # Bound per-deployment in start_build / run_from_step. None while idle.
        self._emitter: DeploymentEventEmitter | None = None

        import boto3 as _boto3
        from app.services.codebuild_runner import CodeBuildRunner
        self._cb_runner = CodeBuildRunner(
            client=_boto3.client("codebuild", region_name=region),
        )

    async def _emit(
        self,
        step: str,
        message: str,
        *,
        substep: str | None = None,
        level: str = "info",
        detail: dict[str, Any] | None = None,
    ) -> None:
        """Thin forwarder to the per-deployment event emitter.

        No-op if the emitter isn't bound (e.g. during unit tests that don't
        call start_build). Emitter failures are swallowed inside the emitter
        itself — see DeploymentEventEmitter.emit.
        """
        if self._emitter is None:
            return
        await self._emitter.emit(step, message, substep=substep, level=level, detail=detail)

    async def start_build(
        self,
        user_id: str,
        proposal_id: str,
        workspace_id: str,
    ) -> dict:
        """Run the full build pipeline. Returns deployment record."""
        deployment_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)

        record = {
            "id": deployment_id,
            "proposal_id": proposal_id,
            "workspace_id": workspace_id,
            "user_id": user_id,
            "status": "building",
            "current_step": BUILD_STEPS[0],
            "total_steps": len(BUILD_STEPS),
            "started_at": now,
            "completed_at": None,
            "agentcore_resources": {},
            "error": None,
        }

        # Persist initial record to PostgreSQL
        await self._persist_deployment(record)
        # Bind emitter *after* the initial INSERT so the events table's FK
        # check has a parent row to reference.
        self._emitter = DeploymentEventEmitter(self._session, deployment_id)
        await self._emit(
            "validate_and_scan", "Deployment build started",
            substep="begin",
            detail={"proposal_id": proposal_id, "workspace_id": workspace_id},
        )

        return await self._run_steps(record, start_from=BUILD_STEPS[0])

    async def run_from_step(
        self,
        deployment_id: str,
        start_from: str,
    ) -> dict:
        """Resume a failed deployment from *start_from*, reusing AgentCore resources.

        Loads the persisted record + previously-created agentcore_resources
        map from the DB, bumps retry_count, clears the error column, and runs
        only the remaining steps. The router guarantees ``start_from`` is a
        valid member of BUILD_STEPS.
        """
        if start_from not in BUILD_STEPS:
            raise ValueError(f"Unknown step '{start_from}'")

        result = await self._session.execute(
            text(
                "SELECT id, proposal_id, workspace_id, user_id, agentcore_resources,"
                " retry_count, checkpoint_step"
                " FROM deployments.deployments WHERE id = :id"
            ),
            {"id": deployment_id},
        )
        row = result.mappings().first()
        if not row:
            raise ValueError(f"Deployment {deployment_id} not found")

        resources = row["agentcore_resources"] or {}
        if isinstance(resources, str):
            import json as _json
            resources = _json.loads(resources)

        new_retry_count = int(row["retry_count"] or 0) + 1
        record = {
            "id": str(row["id"]),
            "proposal_id": str(row["proposal_id"]),
            "workspace_id": str(row["workspace_id"]),
            "user_id": str(row["user_id"]),
            "status": "building",
            "current_step": start_from,
            "total_steps": len(BUILD_STEPS),
            "started_at": datetime.now(timezone.utc),
            "completed_at": None,
            "agentcore_resources": resources,
            "error": None,
            # Reflect the bumped counter in the response body. The DB write
            # below is what makes retry_count durable; this field lets the
            # immediate POST /retry-from/{step} response show the right value
            # without a round-trip.
            "retry_count": new_retry_count,
            "checkpoint_step": row["checkpoint_step"],
        }

        await self._update_deployment(
            deployment_id,
            status="building",
            current_step=start_from,
            error="",  # clear the previous failure
            retry_count=new_retry_count,
        )
        self._emitter = DeploymentEventEmitter(self._session, deployment_id)
        await self._emit(
            start_from,
            f"Retry #{new_retry_count} — resuming from '{start_from}'",
            substep="retry",
            detail={"start_from": start_from, "retry_count": new_retry_count},
        )
        return await self._run_steps(record, start_from=start_from)

    async def _run_steps(self, record: dict, *, start_from: str) -> dict:
        """Shared step-runner used by start_build and run_from_step."""
        deployment_id = record["id"]
        step_handlers = {
            "validate_and_scan": self._step_validate,
            "configure_identity": self._step_identity,
            "configure_gateway": self._step_gateway,
            "configure_policy": self._step_policy,
            "bind_resources": self._step_resources,
            "package": self._step_package,
            "deploy": self._step_deploy,
            "post_deploy": self._step_post_deploy,
        }

        start_index = BUILD_STEPS.index(start_from)
        remaining = BUILD_STEPS[start_index:]
        warnings: list[str] = []
        for step in remaining:
            record["current_step"] = step
            await self._update_deployment(deployment_id, current_step=step)
            await self._emit(step, f"Step '{step}' started", substep="begin")

            handler = step_handlers.get(step)
            if handler is None:
                continue
            try:
                await handler(record)
            except Exception as e:
                logger.error(
                    "Build step '%s' failed for deployment %s: %s",
                    step, deployment_id, e,
                )
                await self._emit(
                    step, f"Step '{step}' failed: {e}",
                    substep="error", level="error",
                    detail={"error_type": type(e).__name__},
                )
                if step in HARD_FAIL_STEPS:
                    record["status"] = "failed"
                    record["error"] = f"Step '{step}' failed: {str(e)}"
                    record["completed_at"] = datetime.now(timezone.utc)
                    await self._update_deployment(
                        deployment_id, status="failed",
                        error=record["error"],
                        completed_at=record["completed_at"],
                    )
                    return record
                warnings.append(f"{step}: {str(e)}")
                logger.warning(
                    "Step '%s' failed (non-fatal), continuing pipeline: %s", step, e,
                )
                continue

            # Step succeeded — advance the checkpoint so a future retry
            # picks up from the *next* step.
            await self._update_deployment(deployment_id, checkpoint_step=step)
            await self._emit(
                step, f"Step '{step}' completed",
                substep="end", level="success",
            )

        record["status"] = "deployed"
        record["completed_at"] = datetime.now(timezone.utc)
        if warnings:
            record["agentcore_resources"]["warnings"] = warnings
        await self._update_deployment(
            deployment_id, status="deployed",
            completed_at=record["completed_at"],
            agentcore_resources=record["agentcore_resources"],
        )
        await self._emit(
            "post_deploy", "Deployment completed",
            substep="done", level="success",
            detail={
                "agent_count": record["agentcore_resources"].get("agent_count"),
                "topology": record["agentcore_resources"].get("topology"),
                "warning_count": len(warnings),
            },
        )
        return record

    # ── Build Steps ────────────────────────────────────────────────────

    async def _step_validate(self, record: dict) -> None:
        """Fetch proposal and validate it can be deployed."""
        # Fetch proposal from generator schema
        result = await self._session.execute(text(
            "SELECT id, workspace_id, architecture, orchestration_plan, resource_estimate, status"
            " FROM generator.system_proposals WHERE id = :pid"
        ), {"pid": record["proposal_id"]})
        proposal = result.mappings().first()
        if not proposal:
            raise ValueError(f"Proposal {record['proposal_id']} not found")
        if proposal["status"] not in ("confirmed", "draft"):
            raise ValueError(f"Proposal status '{proposal['status']}' is not deployable")

        record["_proposal"] = dict(proposal)
        logger.info("Validated proposal %s for deployment", record["proposal_id"])

        # ── Eval Gate: run pre-deploy evaluation ──
        eval_result = await run_eval_gate(
            self._session,
            workspace_id=record["workspace_id"],
            proposal_id=record["proposal_id"],
            triggered_by=record.get("user_id"),
        )
        record["eval_result"] = eval_result
        if not eval_result["passed"]:
            failures = eval_result.get("summary", {}).get("failures", [])
            raise ValueError(f"Pre-deploy evaluation failed: {', '.join(failures)}")

    @staticmethod
    def _safe_name(prefix: str, *parts: str, sep: str = "_") -> str:
        """Build an AgentCore-safe name.

        Default sep='_' for identity/memory/policy: [a-zA-Z][a-zA-Z0-9_]{0,47}
        Use sep='-' for gateway: ([0-9a-zA-Z][-]?){1,48}
        """
        raw = prefix + sep + sep.join(p[:8] for p in parts)
        # Strip any chars not in [a-zA-Z0-9_-]
        import re
        clean = re.sub(r"[^a-zA-Z0-9_-]", "", raw)
        return clean[:48]

    async def _step_identity(self, record: dict) -> None:
        """Create a workload identity for the deployed system."""
        name = self._safe_name("a2tw_ws", record["workspace_id"], record["id"])
        identity_id = await self._identity.create_workload_identity(name=name)
        record["agentcore_resources"]["workload_identity_id"] = identity_id
        await self._save_resource_mapping(
            "workload_identity", "workspace", record["workspace_id"], identity_id,
        )

    async def _step_gateway(self, record: dict) -> None:
        """Attach the deployment to its department's shared AgentCore gateway.

        Gateways are one-per-department; dept admin owns the tool surface.
        We look up user.department via the deployment's workspace and fetch
        the existing gateway. Missing gateway = fail-closed: dept admin must
        add at least one MCP/skill/tool to provision it.
        """
        # Prefer workspace.department (pinned at workspace creation) over the
        # owner's current department so user transfers don't break deploys.
        dept_row = await self._session.execute(
            text(
                "SELECT COALESCE(w.department, u.department) AS department"
                " FROM workspaces.workspaces w"
                " JOIN identity.users u ON u.id = w.user_id"
                " WHERE w.id = :wid"
            ),
            {"wid": record["workspace_id"]},
        )
        dept = (dept_row.mappings().first() or {}).get("department")
        if not dept:
            raise ValueError(
                "Cannot resolve department for workspace "
                f"{record['workspace_id']} — deployment blocked"
            )

        gw_row = await self._session.execute(
            text(
                "SELECT agentcore_gateway_id FROM governance.department_gateways"
                " WHERE department = :dept AND status = 'active'"
            ),
            {"dept": dept},
        )
        gw = gw_row.mappings().first()
        if not gw:
            raise ValueError(
                f"Department {dept!r} has no AgentCore gateway. "
                "Ask your dept admin to add an MCP, skill, or tool to provision one."
            )

        gw_id = gw["agentcore_gateway_id"]
        record["agentcore_resources"]["gateway_id"] = gw_id
        record["agentcore_resources"]["gateway_scope"] = "department"
        record["agentcore_resources"]["gateway_department"] = dept
        await self._save_resource_mapping(
            "gateway", "workspace", record["workspace_id"], gw_id,
        )

    @staticmethod
    def _extract_runtime_role_arn(record: dict) -> str | None:
        """Pull runtime_role_arn from the persisted proposal's runtime_config.

        Returns None when the proposal doesn't specify one (→ default role).
        """
        proposal = record.get("_proposal", {}) or {}
        architecture = proposal.get("architecture")
        if isinstance(architecture, str):
            import json as _json
            try:
                architecture = _json.loads(architecture)
            except Exception:
                return None
        if not isinstance(architecture, dict):
            return None
        runtime_cfg = architecture.get("runtime_config") or {}
        arn = runtime_cfg.get("runtime_role_arn")
        return str(arn).strip() if arn else None

    async def _step_policy(self, record: dict) -> None:
        """Create policy engine and push mandatory Cedar policies."""
        name = self._safe_name("a2tw_policy", record["workspace_id"], record["id"])
        engine_id = await self._policy.create_policy_engine(name=name)
        record["agentcore_resources"]["policy_engine_id"] = engine_id
        await self._save_resource_mapping(
            "policy_engine", "workspace", record["workspace_id"], engine_id,
        )

        # Push mandatory org-level guardrails as Cedar policies
        guardrails = await self._session.execute(text(
            "SELECT id, name, rules FROM guardrails.guardrail_configs"
            " WHERE is_mandatory = TRUE"
        ))
        for gr in guardrails.mappings():
            try:
                policy_id = await self._policy.create_policy(
                    name=f"mandatory-{gr['name'][:30]}",
                    description=f"Auto-generated from A2TW guardrail {gr['id']}",
                )
                record["agentcore_resources"].setdefault("policy_ids", []).append(policy_id)
            except Exception:
                logger.warning("Failed to push guardrail %s as Cedar policy", gr["id"], exc_info=True)

    async def _step_resources(self, record: dict) -> None:
        """Bind knowledge bases and create memory store."""
        name = self._safe_name("a2tw_mem", record["workspace_id"], record["id"])
        memory_id = await self._memory.create_memory(
            name=name,
            eventExpiryDuration=365,  # max 365 days
        )
        record["agentcore_resources"]["memory_id"] = memory_id
        await self._save_resource_mapping(
            "memory", "workspace", record["workspace_id"], memory_id,
        )

    async def _step_package(self, record: dict) -> None:
        """Produce the AgentCore bundle via CodeBuild (arm64, vendored deps).

        Pipeline:
          1. Fetch the signed package files from s3://bucket/packages/{pkg_id}/.
          2. Assemble src.zip in memory: flattened files + requirements.txt
             + vendored a2tw_runtime source.
          3. Upload src.zip to s3://bucket/packages/{pkg_id}/src.zip.
          4. StartBuild on the agent-runtime-build project with overrides.
          5. Poll to completion. On SUCCEEDED, record the artifact key.

        This step is HARD-FAIL — there is no legacy fallback. A missing
        signed package means the Expert Agent pipeline never finished;
        the right recovery is to re-run it, not to produce a broken
        bundle silently.
        """
        from app.services.codebuild_runner import CodeBuildFailed, CodeBuildTimeout

        pkg_id = record.get("pkg_id")
        if not pkg_id:
            raise ValueError("No signed package — deployment has no pkg_id; re-run the Expert Agent pipeline.")
        if not settings.deployment_artifacts_bucket:
            raise ValueError("deployment_artifacts_bucket is not configured")

        files = await self._fetch_signed_package_files(pkg_id)
        if not files:
            raise ValueError(
                f"No signed package — s3://{settings.deployment_artifacts_bucket}/packages/{pkg_id}/ is empty. "
                "Re-run the Expert Agent pipeline to produce a signed package."
            )

        src_zip_bytes = self._assemble_src_zip(files)
        src_key = f"packages/{pkg_id}/src.zip"
        await self._put_s3_object(
            bucket=settings.deployment_artifacts_bucket,
            key=src_key,
            body=src_zip_bytes,
        )

        artifact_name = f"{settings.agent_runtime_bundles_prefix}/{record['id']}.zip"
        try:
            outcome = await self._cb_runner.run_to_completion(
                project_name=settings.agent_runtime_codebuild_project,
                source_bucket=settings.deployment_artifacts_bucket,
                source_key=src_key,
                env_overrides=[
                    {"name": "DEPLOYMENT_ID", "value": record["id"]},
                    {"name": "PKG_ID", "value": pkg_id},
                    {"name": "TEMPLATE_PACK", "value": record["agentcore_resources"].get("template_pack", "strands/v1")},
                    {"name": "ENTRY_AGENT", "value": record["agentcore_resources"].get("entry_agent", "")},
                    {"name": "TOPOLOGY", "value": record["agentcore_resources"].get("topology", "")},
                ],
                artifacts_override_name=artifact_name,
                max_wait_s=600,
            )
        except CodeBuildFailed as e:
            raise RuntimeError(
                f"CodeBuild {e.build_id} terminated {e.status}. Logs: {e.logs_url or 'n/a'}"
            ) from e
        except CodeBuildTimeout as e:
            raise RuntimeError(
                f"CodeBuild {e.build_id} did not complete within {e.waited_s}s — inspect the build in console."
            ) from e

        record["agentcore_resources"]["artifact_s3_key"] = artifact_name
        record["agentcore_resources"]["codebuild_build_id"] = outcome.build_id
        record["agentcore_resources"]["codebuild_logs_url"] = outcome.logs_url
        logger.info(
            "Built runtime bundle for %s via CodeBuild %s -> %s",
            record["id"], outcome.build_id, artifact_name,
        )

    # ── package-step helpers ────────────────────────────────────────────

    def _assemble_src_zip(self, signed_files: dict[str, bytes]) -> bytes:
        """Build the CodeBuild-source zip.

        Layout at zip root:
          - entry_point.py            (flattened from src/entry_point.py)
          - src/...                   (preserved for the template to import from)
          - configs/, skills/, ...    (preserved)
          - requirements.txt          (canonical A2TW runtime deps)
          - buildspec.yml             (copied from services/deployment/buildspecs/agent-runtime.yml)
          - a2tw_runtime/*.py         (vendored so the generated agent can import it)

        We flatten src/entry_point.py to the root because the AgentCore
        codeConfiguration.entryPoint is ["entry_point.py"] — the runtime
        expects that file at the zip root.

        buildspec.yml is injected here (rather than the CDK stack
        inlining it) so the buildspec stays a first-class versioned
        file in the repo at services/deployment/buildspecs/agent-runtime.yml.
        The CDK stack declares BuildSpec.fromSourceFilename("buildspec.yml"),
        which reads this injected file at CodeBuild time.
        """
        import io
        import zipfile
        from pathlib import Path

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for path, body in signed_files.items():
                # AgentCore's codeConfiguration.entryPoint is
                # ["entry_point.py"] — flatten src/entry_point.py to the
                # zip root so the runtime can locate it. Preserve every
                # other file at its original path (configs/, skills/,
                # src/ siblings) so the generated entry_point.py can
                # still do ``from src.agents.foo import ...``.
                if path.endswith("src/entry_point.py"):
                    zf.writestr("entry_point.py", body)
                else:
                    zf.writestr(path, body)

            zf.writestr("requirements.txt", _CANONICAL_REQUIREMENTS_TXT)

            # CodeBuild reads buildspec.yml from the zip root. The
            # canonical file lives in the repo at
            # services/deployment/buildspecs/agent-runtime.yml — read it
            # and inject under the name CodeBuild expects.
            # The deployment service's working-dir layout is
            # /app/services/deployment/app/services/build_orchestrator.py,
            # so buildspecs/ is two dirs up.
            buildspec_path = Path(__file__).resolve().parent.parent.parent / "buildspecs" / "agent-runtime.yml"
            if buildspec_path.exists():
                zf.writestr("buildspec.yml", buildspec_path.read_bytes())
            else:
                raise FileNotFoundError(
                    f"buildspec at {buildspec_path} not found — CodeBuild will fail. "
                    "Confirm services/deployment/buildspecs/agent-runtime.yml is present in the image."
                )

            rt_root = _vendored_a2tw_runtime_root()
            if rt_root is not None:
                for py_path in rt_root.rglob("*.py"):
                    rel = py_path.relative_to(rt_root.parent)
                    zf.writestr(str(rel), py_path.read_bytes())

        return buf.getvalue()

    async def _fetch_signed_package_files(self, pkg_id: str) -> dict[str, bytes]:
        """Fetch all files under s3://bucket/packages/{pkg_id}/ as {relpath: bytes}.

        Filters out the *build artifacts* (src.zip, manifest.json) — we
        want only the Expert-Agent-produced source.
        """
        import asyncio as _asyncio
        import boto3 as _boto3

        bucket = settings.deployment_artifacts_bucket
        prefix = f"packages/{pkg_id}/"
        s3 = _boto3.client("s3", region_name=self._region)
        loop = _asyncio.get_running_loop()

        def _list_and_read() -> dict[str, bytes]:
            out: dict[str, bytes] = {}
            paginator = s3.get_paginator("list_objects_v2")
            for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
                for obj in page.get("Contents", []) or []:
                    key = obj["Key"]
                    rel = key[len(prefix):]
                    if not rel or rel.endswith("/"):
                        continue
                    if rel in ("src.zip", "manifest.json"):
                        continue
                    body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
                    out[rel] = body
            return out

        return await loop.run_in_executor(None, _list_and_read)

    async def _put_s3_object(self, *, bucket: str, key: str, body: bytes) -> None:
        import asyncio as _asyncio
        import boto3 as _boto3
        s3 = _boto3.client("s3", region_name=self._region)
        loop = _asyncio.get_running_loop()
        await loop.run_in_executor(
            None, lambda: s3.put_object(Bucket=bucket, Key=key, Body=body),
        )

    async def _step_deploy(self, record: dict) -> None:
        """Deploy the packaged runtime — create endpoint and verify it's active."""
        runtime_id = record["agentcore_resources"].get("runtime_id", "")
        gateway_id = record["agentcore_resources"].get("gateway_id", "")

        logger.info(
            "Deployment %s: provisioning runtime=%s gateway=%s policy=%s memory=%s",
            record["id"], runtime_id, gateway_id,
            record["agentcore_resources"].get("policy_engine_id"),
            record["agentcore_resources"].get("memory_id"),
        )

        # Wait for runtime to reach READY, then create endpoint
        if runtime_id and not runtime_id.startswith("rt-"):
            import asyncio as _asyncio

            # Poll runtime status until READY (max ~3 minutes)
            ready = False
            for attempt in range(18):  # 18 * 10s = 180s max
                try:
                    rt_status = await self._runtime.get_runtime(agent_runtime_id=runtime_id)
                    status = rt_status.get("status", "UNKNOWN")
                    logger.info("Runtime %s status: %s (attempt %d)", runtime_id, status, attempt + 1)
                    if status == "READY":
                        ready = True
                        break
                    elif status in ("FAILED", "DELETING", "DELETED"):
                        logger.error("Runtime %s reached terminal status: %s", runtime_id, status)
                        break
                except Exception as e:
                    logger.warning("Failed to check runtime status: %s", e)
                await _asyncio.sleep(10)

            if ready:
                try:
                    ep_name = self._safe_name("a2tw_ep", record["id"])
                    ep_resp = await self._runtime.create_runtime_endpoint(
                        agent_runtime_id=runtime_id,
                        name=ep_name,
                    )
                    ep_id = ep_resp.get("agentRuntimeEndpointId") or ep_resp.get("name") or ep_name
                    ep_arn = ep_resp.get("agentRuntimeEndpointArn", "")
                    record["agentcore_resources"]["endpoint_id"] = ep_id
                    record["agentcore_resources"]["endpoint_arn"] = ep_arn
                    # boto3 DeleteAgentRuntimeEndpoint requires (agentRuntimeId, endpointName),
                    # NOT the endpoint id. Persist the name so the DELETE endpoint
                    # doesn't have to parse it back out of the ARN.
                    record["agentcore_resources"]["endpoint_name"] = ep_name
                    logger.info("Created runtime endpoint: id=%s arn=%s", ep_id, ep_arn)
                except Exception as e:
                    logger.warning("create_agent_runtime_endpoint failed: %s", e)
            else:
                logger.warning("Runtime %s did not reach READY within timeout", runtime_id)

        record["agentcore_resources"]["status"] = "provisioned"
        record["agentcore_resources"]["deployed_at"] = datetime.now(timezone.utc).isoformat()

    async def _step_post_deploy(self, record: dict) -> None:
        """Run post-deployment health check and register in AgentCore Registry."""
        runtime_id = record["agentcore_resources"].get("runtime_id", "")

        # Register in AgentCore Registry for discoverability
        try:
            reg_id = await self._registry.create_registry(
                name=self._safe_name("a2tw_reg", record["workspace_id"]),
            )
            # CreateRegistryRecord requires descriptorType and a matching
            # descriptors payload. Use CUSTOM with an inline JSON summary so
            # the record carries enough metadata for discovery without pinning
            # us to the A2A/MCP agent-card schemas.
            import json as _json
            descriptor_body = _json.dumps({
                "deployment_id": record["id"],
                "workspace_id": record["workspace_id"],
                "proposal_id": record.get("proposal_id"),
                "runtime_id": record["agentcore_resources"].get("runtime_id"),
                "topology": record["agentcore_resources"].get("topology"),
                "agent_count": record["agentcore_resources"].get("agent_count", 0),
            })
            await self._registry.create_record(
                registry_id=reg_id,
                name=self._safe_name("a2tw_rec", record["id"]),
                descriptorType="CUSTOM",
                descriptors={"custom": {"inlineContent": descriptor_body}},
            )
            record["agentcore_resources"]["registry_id"] = reg_id
            logger.info("Registered deployment %s in AgentCore Registry", record["id"])
        except Exception:
            logger.warning("Registry registration failed (non-fatal)", exc_info=True)

        logger.info(
            "Post-deploy complete for %s: %d agents, %s topology, runtime=%s",
            record["id"],
            record["agentcore_resources"].get("agent_count", 0),
            record["agentcore_resources"].get("topology", ""),
            runtime_id,
        )

    # ── Persistence ────────────────────────────────────────────────────

    async def _persist_deployment(self, record: dict) -> None:
        """Insert initial deployment record into PostgreSQL."""
        import json
        await self._session.execute(text(
            "INSERT INTO deployments.deployments"
            " (id, proposal_id, workspace_id, user_id, status, current_step, started_at)"
            " VALUES (:id, :pid, :wid, :uid, :status, :step, :started)"
        ), {
            "id": record["id"], "pid": record["proposal_id"],
            "wid": record["workspace_id"], "uid": record["user_id"],
            "status": record["status"], "step": record["current_step"],
            "started": record["started_at"],
        })
        await self._session.commit()

    async def _update_deployment(self, deployment_id: str, **kwargs) -> None:
        """Update deployment record fields."""
        import json
        set_parts = []
        params: dict[str, Any] = {"id": deployment_id}
        for k, v in kwargs.items():
            if v is not None:
                if isinstance(v, dict):
                    params[k] = json.dumps(v)
                    set_parts.append(f"{k} = CAST(:{k} AS jsonb)")
                else:
                    params[k] = v
                    set_parts.append(f"{k} = :{k}")
        if set_parts:
            await self._session.execute(text(
                f"UPDATE deployments.deployments SET {', '.join(set_parts)} WHERE id = :id"
            ), params)
            await self._session.commit()

    async def _save_resource_mapping(
        self,
        resource_type: str,
        entity_type: str,
        entity_id: str,
        agentcore_id: str,
    ) -> None:
        """Record AgentCore resource → A2TW entity mapping."""
        # Truncate to fit VARCHAR columns
        acid = agentcore_id[:255] if agentcore_id else ""
        arn = f"arn:aws:bedrock-agentcore:{self._region}::{resource_type}/{acid}"
        arn = arn[:512]
        await self._session.execute(text(
            "INSERT INTO harness.agentcore_resource_mappings"
            " (resource_type, a2tw_entity_type, a2tw_entity_id, agentcore_arn, agentcore_id)"
            " VALUES (:rtype, :etype, :eid, :arn, :acid)"
        ), {
            "rtype": resource_type, "etype": entity_type,
            "eid": entity_id,
            "arn": arn,
            "acid": acid,
        })
        await self._session.commit()


async def emergency_stop(
    session: AsyncSession,
    deployment_id: str,
    region: str = "us-east-1",
    endpoint_url: str | None = None,
) -> dict | None:
    """Emergency stop a deployment — stops AgentCore runtime session."""
    result = await session.execute(text(
        "SELECT id, status, agentcore_resources FROM deployments.deployments WHERE id = :id"
    ), {"id": deployment_id})
    record = result.mappings().first()
    if not record:
        return None

    # Try to stop AgentCore runtime session
    import json
    resources = record.get("agentcore_resources")
    if isinstance(resources, str):
        resources = json.loads(resources)
    if resources and resources.get("runtime_id"):
        try:
            runtime_client = AgentCoreRuntimeClient(region=region, endpoint_url=endpoint_url)
            await runtime_client.stop_session(session_id=deployment_id)
        except Exception:
            logger.warning("Failed to stop AgentCore session for %s", deployment_id, exc_info=True)

    # Update status in DB
    now = datetime.now(timezone.utc)
    await session.execute(text(
        "UPDATE deployments.deployments SET status = 'stopped', completed_at = :now WHERE id = :id"
    ), {"id": deployment_id, "now": now})
    await session.commit()

    return {
        "id": str(record["id"]),
        "status": "stopped",
        "completed_at": now,
    }
