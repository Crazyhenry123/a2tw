"""Deployment package review API.

Endpoints:
  POST /api/v1/packages/build                          — build + upload from a proposal
  GET  /api/v1/packages                                — list packages for a workspace
  GET  /api/v1/packages/{pkg_id}                       — manifest + signed URLs
  GET  /api/v1/packages/{pkg_id}/files/{path}          — proxy file content from S3
  PUT  /api/v1/packages/{pkg_id}/files/{path}          — update file + recompute checksum
  POST /api/v1/packages/{pkg_id}/sign                  — freeze the package for deploy
  POST /api/v1/packages/{pkg_id}/repair                — Phase 5.2b: enqueue a repair job
  GET  /api/v1/packages/{pkg_id}/repair/{repair_job_id} — read repair job state
"""

from __future__ import annotations

import ast
import asyncio
import functools
import hashlib
import io
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

import boto3
from fastapi import APIRouter, Depends, HTTPException, Path, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.permissions import require_write_permission
from app.config import settings
from app.dependencies import get_current_user, get_session
from app.services.package_builder import PackageBuilder
from app.services.skill_resolver import PackageBuildError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/packages", tags=["packages"])


# ── Helpers ──────────────────────────────────────────────────────────

# Module-level S3 client — boto3 clients are thread-safe and reusable.
# Creating a fresh client per request would leak HTTP connections under load.
_S3_CLIENT = None


def _s3_client():
    global _S3_CLIENT
    if _S3_CLIENT is None:
        _S3_CLIENT = boto3.client("s3", region_name=settings.bedrock_region)
    return _S3_CLIENT


async def _ensure_workspace_access(
    session: AsyncSession, user: dict, workspace_id: str,
) -> None:
    """Verify the caller can access *workspace_id*.

    Level 0 (superadmin) sees every workspace.
    Level 1 (dept admin) sees workspaces owned by users in their department.
    Level 2+ (regular user / readonly) sees only workspaces they own.

    Raises 403 if the check fails. Called after _fetch_package on every
    endpoint that returns package contents or mutates state — a user must
    not be able to browse / edit / sign packages under another workspace's
    id by guessing UUIDs.
    """
    level = user.get("role_level")
    if level == 0:
        return

    uid = user.get("id")
    dept = user.get("department")
    result = await session.execute(
        text(
            "SELECT w.user_id, u.department FROM workspaces.workspaces w"
            " JOIN identity.users u ON u.id = w.user_id"
            " WHERE w.id = :wid"
        ),
        {"wid": workspace_id},
    )
    row = result.mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Workspace not found")
    if level == 1 and row["department"] == dept:
        return
    if str(row["user_id"]) == str(uid):
        return
    raise HTTPException(status_code=403, detail="Access denied")


def _signed_url(bucket: str, key: str, expires: int = 300) -> str:
    # 5-minute TTL: long enough for the reviewer to click through files in
    # the UI, short enough that accidentally-shared URLs expire quickly.
    try:
        return _s3_client().generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket, "Key": key},
            ExpiresIn=expires,
        )
    except Exception as e:
        logger.warning("Failed to generate signed URL for %s: %s", key, e)
        return ""


async def _load_proposal(session: AsyncSession, proposal_id: str) -> dict:
    result = await session.execute(text(
        "SELECT id, workspace_id, architecture, orchestration_plan, "
        "       resource_estimate, status, system_type "
        "  FROM generator.system_proposals WHERE id = :pid"
    ), {"pid": proposal_id})
    row = result.mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if row["status"] not in ("confirmed", "draft"):
        raise HTTPException(
            status_code=409,
            detail=f"Proposal status '{row['status']}' is not buildable",
        )

    architecture = row["architecture"] or {}
    if isinstance(architecture, str):
        architecture = json.loads(architecture)
    orchestration = row["orchestration_plan"] or {}
    if isinstance(orchestration, str):
        orchestration = json.loads(orchestration)
    resource_estimate = row["resource_estimate"] or {}
    if isinstance(resource_estimate, str):
        resource_estimate = json.loads(resource_estimate)

    # Shape the DB row into ProposalV2 contract. If the proposal was
    # persisted in V1 shape, adapt minimally so the builder can still run.
    agents = architecture.get("agents") or []
    topology = {
        "type": architecture.get("pattern") or orchestration.get("pattern") or "single",
        "entry_agent": orchestration.get("entry_point") or (
            agents[0].get("name") if agents else ""
        ),
        "connections": architecture.get("connections") or orchestration.get("flow") or [],
    }
    return {
        "schema_version": "v2",
        "id": str(row["id"]),
        "workspace_id": str(row["workspace_id"]),
        "agents": [
            {
                "name": a.get("name", f"agent_{i}"),
                "role": a.get("role", a.get("description", "specialist")),
                "system_prompt": a.get("system_prompt", ""),
                "model_id": a.get("model", a.get("model_id", "us.anthropic.claude-sonnet-4-6-v1")),
                "skills": a.get("skills", []),
                "mcp_servers": a.get("mcp_servers", []),
                "knowledge_bases": a.get("knowledge_bases", []),
                "data_sources": a.get("data_sources", []),
                "guardrails": a.get("guardrails", []),
                "memory_config": a.get("memory_config", {}),
                "tools": a.get("tools", []),
            }
            for i, a in enumerate(agents)
        ],
        "topology": topology,
        "runtime_config": architecture.get("runtime_config", {}),
        "policies": architecture.get("policies", []),
        "resource_estimate": resource_estimate,
        "status": row["status"],
    }


# ── Endpoints ────────────────────────────────────────────────────────


class BuildPackageRequest(BaseModel):
    proposal_id: str = Field(..., min_length=1, description="ID of the proposal to build from")
    # Legacy repair-loop field; ignored now that every build upserts
    # by proposal_id. Kept so older clients don't 422 on unknown
    # field.
    reuse_pkg_id: str | None = Field(default=None, description="Deprecated.")


@router.post("/build", status_code=201)
async def build_package(
    body: BuildPackageRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Build a deployment package from a confirmed proposal."""
    require_write_permission(user, "deployments", "manage")

    proposal = await _load_proposal(session, body.proposal_id)
    await _ensure_workspace_access(session, user, proposal["workspace_id"])
    bucket = settings.packages_bucket

    builder = PackageBuilder(
        s3_client=_s3_client() if bucket else None,
        session_factory=request.app.state.session_factory,
        bucket=bucket,
        region=settings.bedrock_region,
    )
    # One proposal ↔ one package (migration 024). Look up the existing
    # row; if it's ``deployed``, block rebuild — user must create a new
    # proposal revision. Otherwise we overwrite the row in place so
    # history stays small + the review URL stays stable forever.
    existing = (await session.execute(text(
        "SELECT pkg_id, status FROM deployments.deployment_packages "
        " WHERE proposal_id = :pr"
    ), {"pr": body.proposal_id})).mappings().first()
    if existing and existing["status"] == "deployed":
        raise HTTPException(
            status_code=409,
            detail=(
                "Package for this proposal is already deployed. Create a "
                "new proposal revision to ship another change."
            ),
        )

    try:
        # Always build in non-strict mode so skill-authorization and
        # code-validation findings land on the manifest instead of
        # aborting the whole build. That's the entry point into the
        # Phase 5 repair flow: the user lands on the review page, sees
        # the findings card, and clicks "Ask expert to fix" to drive
        # the persona.
        pkg = await builder.build(proposal=proposal, strict=False)

        # Derive row status from manifest findings. Packages with
        # findings are still row-persisted (so the repair flow can
        # read/patch them) but marked ``build_failed`` so downstream
        # sign/deploy gates refuse to promote them until the findings
        # are cleared.
        manifest = pkg.manifest
        has_findings = bool(
            manifest.get("skill_authorization_errors")
            or manifest.get("validation_errors")
        )
        row_status = "build_failed" if has_findings else "built"

        if existing:
            # Upsert path: keep the prior pkg_id so the review URL
            # stays valid across build cycles. Rebuild always clears
            # signed_at + signed_by (the manifest content changed,
            # signature no longer applies).
            pkg.pkg_id = str(existing["pkg_id"])
            await session.execute(text(
                "UPDATE deployments.deployment_packages "
                "   SET manifest = :manifest, "
                "       content_hash = :hash, "
                "       status = :status, "
                "       s3_prefix = :prefix, "
                "       signed_at = NULL, "
                "       signed_by = NULL, "
                "       built_at = NOW() "
                " WHERE pkg_id = :pkg"
            ), {
                "pkg": pkg.pkg_id,
                "prefix": pkg.s3_prefix,
                "hash": pkg.content_hash,
                "manifest": json.dumps(manifest),
                "status": row_status,
            })
        else:
            await session.execute(text(
                "INSERT INTO deployments.deployment_packages "
                "  (pkg_id, workspace_id, proposal_id, s3_prefix, content_hash, manifest, status) "
                "VALUES (:pkg, :ws, :pr, :prefix, :hash, :manifest, :status)"
            ), {
                "pkg": pkg.pkg_id,
                "ws": pkg.workspace_id,
                "pr": pkg.proposal_id,
                "prefix": pkg.s3_prefix,
                "hash": pkg.content_hash,
                "manifest": json.dumps(manifest),
                "status": row_status,
            })
        await session.commit()
        if has_findings:
            logger.info(
                "Built package %s with findings (auth=%d validation=%d) "
                "— user can drive repair from the review page",
                pkg.pkg_id,
                len(manifest.get("skill_authorization_errors") or []),
                len(manifest.get("validation_errors") or []),
            )
    except HTTPException:
        await session.rollback()
        raise
    except Exception as exc:
        await session.rollback()
        logger.exception("Package build failed for proposal %s", body.proposal_id)
        # Surface the exception type + message so the UI's error card
        # can tell the user what broke instead of showing a bare
        # "Package build failed". Don't leak stack frames — the full
        # traceback stays in the server log.
        raise HTTPException(
            status_code=500,
            detail=f"Package build failed: {type(exc).__name__}: {exc}",
        )

    return {
        "pkg_id": pkg.pkg_id,
        "s3_prefix": pkg.s3_prefix,
        "manifest": pkg.manifest,
    }


@router.get("")
async def list_packages(
    workspace_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """List packages for a workspace."""
    await _ensure_workspace_access(session, user, workspace_id)
    result = await session.execute(text(
        "SELECT pkg_id, workspace_id, proposal_id, s3_prefix, content_hash, "
        "       status, built_at, signed_at, signed_by, deployment_id "
        "  FROM deployments.deployment_packages "
        " WHERE workspace_id = :ws "
        " ORDER BY built_at DESC LIMIT 100"
    ), {"ws": workspace_id})
    return [_row_to_summary(r) for r in result.mappings()]


@router.get("/{pkg_id}")
async def get_package(
    pkg_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Return the package manifest plus signed URLs for each file."""
    row = await _fetch_package(session, pkg_id)
    await _ensure_workspace_access(session, user, str(row["workspace_id"]))
    bucket = settings.packages_bucket
    manifest = _load_manifest(row["manifest"])

    signed: dict[str, str] = {}
    if bucket:
        for f in manifest.get("files", []):
            key = f"packages/{row['pkg_id']}/{f['path']}"
            signed[f["path"]] = _signed_url(bucket, key)
    return {
        **_row_to_summary(row),
        "manifest": manifest,
        "signed_urls": signed,
    }


@router.get("/{pkg_id}/files/{path:path}")
async def get_package_file(
    pkg_id: str,
    path: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Proxy a single file from S3 for auth-gated review access."""
    row = await _fetch_package(session, pkg_id)
    await _ensure_workspace_access(session, user, str(row["workspace_id"]))
    manifest = _load_manifest(row["manifest"])
    if not any(f["path"] == path for f in manifest.get("files", [])):
        raise HTTPException(status_code=404, detail="File not in manifest")

    bucket = settings.packages_bucket
    if not bucket:
        raise HTTPException(status_code=503, detail="Packages bucket not configured")

    key = f"packages/{row['pkg_id']}/{path}"
    loop = asyncio.get_running_loop()
    try:
        resp = await loop.run_in_executor(
            None,
            functools.partial(_s3_client().get_object, Bucket=bucket, Key=key),
        )
    except Exception as e:
        logger.warning("S3 get failed for %s: %s", key, e)
        raise HTTPException(status_code=404, detail="File not found in S3")

    body = resp["Body"].read()
    return Response(
        content=body,
        media_type=resp.get("ContentType", "application/octet-stream"),
    )


@router.put("/{pkg_id}/files/{path:path}")
async def put_package_file(
    pkg_id: str,
    path: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Write an edited file back to S3 and update the manifest checksum."""
    require_write_permission(user, "deployments", "manage")

    row = await _fetch_package(session, pkg_id)
    await _ensure_workspace_access(session, user, str(row["workspace_id"]))
    if row["status"] == "deployed":
        raise HTTPException(
            status_code=409,
            detail=(
                "Package is already deployed. Create a new proposal "
                "revision to ship changes."
            ),
        )
    # Edits to a signed package are allowed — we auto-revert the row
    # to ``built`` so the signature (which covered the old manifest)
    # doesn't survive a content change. The user must re-sign after.
    was_signed = row["status"] == "signed"

    manifest = _load_manifest(row["manifest"])
    file_entry = next((f for f in manifest.get("files", []) if f["path"] == path), None)
    if not file_entry:
        raise HTTPException(status_code=404, detail="File not in manifest")

    new_body = await request.body()
    bucket = settings.packages_bucket
    if not bucket:
        raise HTTPException(status_code=503, detail="Packages bucket not configured")

    key = f"packages/{row['pkg_id']}/{path}"
    content_type = request.headers.get("content-type", "application/octet-stream")
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(
        None,
        functools.partial(
            _s3_client().put_object,
            Bucket=bucket, Key=key, Body=new_body, ContentType=content_type,
        ),
    )

    checksum = hashlib.sha256(new_body).hexdigest()
    file_entry["checksum"] = f"sha256:{checksum}"

    try:
        if was_signed:
            # Drop signature metadata + status back to ``built`` so the
            # user is forced to re-sign before deploy.
            await session.execute(text(
                "UPDATE deployments.deployment_packages "
                "   SET manifest = :manifest, "
                "       status = 'built', "
                "       signed_at = NULL, "
                "       signed_by = NULL "
                " WHERE pkg_id = :pkg"
            ), {"manifest": json.dumps(manifest), "pkg": row["pkg_id"]})
        else:
            await session.execute(text(
                "UPDATE deployments.deployment_packages "
                "   SET manifest = :manifest WHERE pkg_id = :pkg"
            ), {"manifest": json.dumps(manifest), "pkg": row["pkg_id"]})
        await session.commit()
    except Exception:
        await session.rollback()
        raise

    return {
        "path": path,
        "checksum": f"sha256:{checksum}",
        "bytes": len(new_body),
        "unsigned": was_signed,
    }


@router.post("/{pkg_id}/sign")
async def sign_package(
    pkg_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Freeze the package: recompute content hash, set signed_at/signed_by."""
    require_write_permission(user, "deployments", "manage")

    row = await _fetch_package(session, pkg_id)
    await _ensure_workspace_access(session, user, str(row["workspace_id"]))
    if row["status"] == "signed":
        return _row_to_summary(row)
    # Deploy gate: packages that failed build (skill-auth or validator
    # findings) must clear findings before signing. The Phase 5 repair
    # flow flips the row back to 'built' once all findings are resolved.
    if row["status"] == "build_failed":
        raise HTTPException(
            status_code=409,
            detail=(
                "Package has unresolved build findings; run the repair "
                "agent or edit the proposal before signing."
            ),
        )
    # Phase 5.4 verification gate: the code must have executed cleanly
    # in a sandbox for the CURRENT content hash. Any file edit
    # invalidates the prior verification the same way it invalidates
    # the signature. Partial index on (pkg_id, content_hash) WHERE
    # passed=TRUE makes this lookup cheap.
    pkg_hash = row["content_hash"] or ""
    ver_row = (await session.execute(text(
        "SELECT 1 FROM deployments.package_verifications "
        " WHERE pkg_id = :pkg AND content_hash = :hash AND passed = TRUE "
        " LIMIT 1"
    ), {"pkg": pkg_id, "hash": pkg_hash})).first()
    if ver_row is None:
        raise HTTPException(
            status_code=409,
            detail=(
                "Package has no passing verification for the current "
                "content hash. Click Verify before signing; any file "
                "edit re-requires verification."
            ),
        )

    manifest = _load_manifest(row["manifest"])

    # Recompute content hash from current file checksums in the manifest
    h = hashlib.sha256()
    for f in sorted(manifest.get("files", []), key=lambda x: x["path"]):
        if f["path"] == "manifest.json":
            continue
        checksum = f["checksum"].removeprefix("sha256:")
        h.update(f["path"].encode("utf-8"))
        h.update(b"\x00")
        h.update(checksum.encode("ascii"))
        h.update(b"\n")
    content_hash = h.hexdigest()
    manifest["content_hash"] = f"sha256:{content_hash}"

    now = datetime.now(timezone.utc)
    # Optimistic lock: only update if still unsigned. Two concurrent sign
    # requests will race at the DB; exactly one wins, the other sees rowcount=0
    # and gets a 409.
    result = await session.execute(text(
        "UPDATE deployments.deployment_packages "
        "   SET status = 'signed', signed_at = :ts, signed_by = :uid, "
        "       content_hash = :hash, manifest = :manifest "
        " WHERE pkg_id = :pkg AND status <> 'signed'"
    ), {
        "ts": now, "uid": user["id"], "hash": content_hash,
        "manifest": json.dumps(manifest), "pkg": row["pkg_id"],
    })
    if result.rowcount == 0:
        await session.rollback()
        raise HTTPException(
            status_code=409,
            detail="Package was signed by another request",
        )
    await session.commit()

    # Re-upload manifest.json so S3 and DB stay in sync
    bucket = settings.packages_bucket
    if bucket:
        try:
            _s3_client().put_object(
                Bucket=bucket,
                Key=f"packages/{row['pkg_id']}/manifest.json",
                Body=json.dumps(manifest, indent=2).encode("utf-8"),
                ContentType="application/json",
            )
        except Exception:
            logger.warning(
                "Failed to re-upload signed manifest for pkg=%s",
                row["pkg_id"], exc_info=True,
            )

    return {
        "pkg_id": row["pkg_id"],
        "status": "signed",
        "signed_at": now.isoformat(),
        "signed_by": user["id"],
        "content_hash": content_hash,
    }


@router.post("/{pkg_id}/validate")
async def validate_package(
    pkg_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Run pre-sign validation on the current package contents.

    Walks the manifest, fetches each file from S3, then:
      - Runs ast.parse() on .py files to catch syntax errors
      - Runs json.loads() on .json files
      - Warns if configs/policy.cedar is empty

    Returns list of {path, line?, message, severity} entries.
    Empty list means clean — OK to sign.
    """
    row = await _fetch_package(session, pkg_id)
    await _ensure_workspace_access(session, user, str(row["workspace_id"]))
    manifest = _load_manifest(row["manifest"])

    bucket = settings.packages_bucket
    if not bucket:
        raise HTTPException(status_code=503, detail="Packages bucket not configured")

    errors: list[dict] = []
    loop = asyncio.get_running_loop()

    for f in manifest.get("files", []):
        path = f["path"]
        if path == "manifest.json":
            continue
        # Skip binary zip artifacts
        if path.endswith(".zip"):
            continue
        # Only validate files we know how to check
        is_py = path.endswith(".py")
        is_json = path.endswith(".json")
        is_cedar = path.endswith(".cedar")
        if not (is_py or is_json or is_cedar):
            continue

        key = f"packages/{row['pkg_id']}/{path}"
        try:
            resp = await loop.run_in_executor(
                None, functools.partial(_s3_client().get_object, Bucket=bucket, Key=key),
            )
            body = resp["Body"].read()
        except Exception as e:
            errors.append({
                "path": path, "severity": "error",
                "message": f"Could not fetch file from S3: {e}",
            })
            continue

        text_body = body.decode("utf-8", errors="replace")

        if is_py:
            try:
                ast.parse(text_body, filename=path)
            except SyntaxError as e:
                errors.append({
                    "path": path, "severity": "error",
                    "line": e.lineno, "message": f"SyntaxError: {e.msg}",
                })
        elif is_json:
            try:
                json.loads(text_body)
            except json.JSONDecodeError as e:
                errors.append({
                    "path": path, "severity": "error",
                    "line": e.lineno, "message": f"Invalid JSON: {e.msg}",
                })
        elif is_cedar:
            if not text_body.strip():
                errors.append({
                    "path": path, "severity": "warning",
                    "message": "Cedar policy is empty — no access controls defined.",
                })

    return {"pkg_id": pkg_id, "errors": errors, "ok": not any(e.get("severity") == "error" for e in errors)}


# ── Phase 5.3/5.4: sandboxed verification + persistence ───────────────


@router.post("/{pkg_id}/verify", status_code=200)
async def verify_package(
    pkg_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Exercise the package in an AgentCore Code Interpreter sandbox.

    Catches runtime failures the static validator can't: unresolved
    imports, missing entry points, circular module graphs. Persists a
    row in ``deployments.package_verifications`` keyed to the current
    ``content_hash`` — Sign Off requires a passing verification for
    the exact hash, so any edit re-requires Verify.

    Rejects on ``deployed`` (terminal) and ``build_failed`` (the user
    should repair before running the verifier).
    """
    require_write_permission(user, "deployments", "manage")
    row = await _fetch_package(session, pkg_id)
    await _ensure_workspace_access(session, user, str(row["workspace_id"]))
    status = row["status"]
    if status == "deployed":
        raise HTTPException(
            status_code=409,
            detail=(
                "Package is already deployed; verification is redundant."
            ),
        )
    if status == "build_failed":
        raise HTTPException(
            status_code=409,
            detail=(
                "Package has unresolved build findings; resolve them "
                "before running Verify."
            ),
        )
    bucket = settings.packages_bucket
    if not bucket:
        raise HTTPException(status_code=503, detail="Packages bucket not configured")

    from app.services.package_verifier import PackageVerifier
    verifier = PackageVerifier(region=settings.bedrock_region)
    manifest = _load_manifest(row["manifest"])
    result = await verifier.verify(
        manifest=manifest,
        bucket=bucket,
        s3_prefix_key=f"packages/{row['pkg_id']}",
    )
    content_hash = row["content_hash"] or ""
    # Persist. We keep every run, newest-first indexed, so Sign can
    # look up "any passing run for this hash" cheaply.
    await session.execute(text(
        "INSERT INTO deployments.package_verifications "
        "  (pkg_id, content_hash, passed, probes, duration_ms, error, verified_by) "
        "VALUES (:pkg, :hash, :passed, CAST(:probes AS jsonb), :dur, :err, :uid)"
    ), {
        "pkg": pkg_id,
        "hash": content_hash,
        "passed": result.passed,
        "probes": json.dumps(result.to_dict()["probes"]),
        "dur": result.duration_ms,
        "err": result.error,
        "uid": user["id"],
    })
    await session.commit()

    payload = result.to_dict()
    payload["pkg_id"] = pkg_id
    payload["content_hash"] = content_hash
    return payload


@router.get("/{pkg_id}/verify")
async def get_latest_verification(
    pkg_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Return the most recent verification run for this package.

    Frontend polls this on mount to decide whether the Verify button
    already has a ``passed`` result it can highlight, vs needing a
    fresh run. Also surfaces whether the latest run matches the
    package's current content hash — if not, the UI treats Verify as
    "stale" and asks the user to re-run.
    """
    row = await _fetch_package(session, pkg_id)
    await _ensure_workspace_access(session, user, str(row["workspace_id"]))
    r = await session.execute(text(
        "SELECT content_hash, passed, probes, duration_ms, error, "
        "       verified_at, verified_by::text AS verified_by "
        "  FROM deployments.package_verifications "
        " WHERE pkg_id = :pkg ORDER BY verified_at DESC LIMIT 1"
    ), {"pkg": pkg_id})
    v = r.mappings().first()
    if v is None:
        return {"exists": False, "content_hash": row["content_hash"]}
    probes = v["probes"]
    if isinstance(probes, str):
        try:
            probes = json.loads(probes)
        except Exception:
            probes = []
    return {
        "exists": True,
        "passed": v["passed"],
        "content_hash": v["content_hash"],
        "package_content_hash": row["content_hash"],
        "stale": v["content_hash"] != row["content_hash"],
        "probes": probes,
        "duration_ms": v["duration_ms"],
        "error": v["error"],
        "verified_at": v["verified_at"].isoformat() if v["verified_at"] else None,
        "verified_by": v["verified_by"],
    }


# ── Phase 5.2b: repair-job routes ─────────────────────────────────────
#
# The deployment service owns the repair_jobs table (it's a deployment
# concern — the job operates on a deployment package) but the actual
# worker lives in system_generator (the expert-agent persona's home).
# Communication: we INSERT a row here, LPUSH to a Redis list, the
# worker BRPOPs and runs. Progress + outcome land back in the same row,
# the GET below is the frontend's polling endpoint.

_REPAIR_QUEUE_KEY = "a2tw:repair_jobs:queue"


@router.post("/{pkg_id}/repair", status_code=202)
async def enqueue_repair_job(
    pkg_id: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Create a repair job for this package and enqueue it for the
    expert-agent worker.

    Returns 202 + ``{repair_job_id, status: "queued"}``. The frontend
    polls GET .../repair/{id} for progress + outcome.

    Refuses if the package has no findings to repair — nothing for
    the agent to do. Refuses if another repair job for this package
    is already queued/running — only one in-flight repair per package.
    """
    require_write_permission(user, "deployments", "manage")
    row = await _fetch_package(session, pkg_id)
    await _ensure_workspace_access(session, user, str(row["workspace_id"]))

    manifest = _load_manifest(row["manifest"])
    resolver_errs = manifest.get("skill_authorization_errors") or []
    validator_errs = manifest.get("validation_errors") or []

    # Also accept "latest verification failed against the current
    # content hash" as a valid repair trigger. Without this the card
    # flashes the CTA but the server refuses, leaving the user with no
    # recovery path when only the sandbox probes failed.
    verify_failed = False
    if not resolver_errs and not validator_errs:
        v = await session.execute(text(
            "SELECT passed, content_hash FROM deployments.package_verifications "
            " WHERE pkg_id = :pkg "
            " ORDER BY verified_at DESC LIMIT 1"
        ), {"pkg": pkg_id})
        latest = v.mappings().first()
        if (
            latest
            and latest["passed"] is False
            and latest["content_hash"] == row["content_hash"]
        ):
            verify_failed = True

    if not resolver_errs and not validator_errs and not verify_failed:
        raise HTTPException(
            status_code=409,
            detail="Package has no findings — nothing to repair.",
        )

    # Refuse if another repair is in flight for this package.
    existing = await session.execute(text(
        "SELECT id FROM deployments.repair_jobs "
        " WHERE package_id = :pkg AND status IN ('queued', 'running') "
        " LIMIT 1"
    ), {"pkg": pkg_id})
    if existing.first():
        raise HTTPException(
            status_code=409,
            detail="A repair job is already in flight for this package.",
        )

    result = await session.execute(text(
        "INSERT INTO deployments.repair_jobs "
        "  (package_id, proposal_id, workspace_id, user_id, status, progress) "
        "VALUES (:pkg, :prop, :ws, :uid, 'queued', CAST('{}' AS jsonb)) "
        "RETURNING id"
    ), {
        "pkg": pkg_id,
        "prop": str(row["proposal_id"]),
        "ws": str(row["workspace_id"]),
        "uid": user["id"],
    })
    repair_job_id = str(result.scalar_one())
    await session.commit()

    redis_client = request.app.state.redis
    if redis_client is not None:
        try:
            await redis_client.lpush(_REPAIR_QUEUE_KEY, repair_job_id)
        except Exception:
            logger.exception(
                "Redis LPUSH failed for repair_job_id=%s — job row created "
                "but worker won't see it until queue is recovered",
                repair_job_id,
            )

    return {"repair_job_id": repair_job_id, "status": "queued"}


@router.get("/{pkg_id}/repair/{repair_job_id}")
async def get_repair_job(
    pkg_id: str,
    repair_job_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Read a repair job's state + progress + (when finished) outcome.

    Frontend polls this endpoint every ~1-2s while ``status`` is
    ``queued`` or ``running``, then shows the final result card.
    """
    row = await _fetch_package(session, pkg_id)
    await _ensure_workspace_access(session, user, str(row["workspace_id"]))

    result = await session.execute(text(
        "SELECT id, package_id, proposal_id, status, progress, outcome, "
        "       created_at, started_at, finished_at "
        "  FROM deployments.repair_jobs "
        " WHERE id = :jid AND package_id = :pkg"
    ), {"jid": repair_job_id, "pkg": pkg_id})
    job = result.mappings().first()
    if job is None:
        raise HTTPException(status_code=404, detail="Repair job not found")

    return {
        "id": str(job["id"]),
        "package_id": str(job["package_id"]),
        "proposal_id": str(job["proposal_id"]),
        "status": job["status"],
        "progress": job["progress"] or {},
        "outcome": job["outcome"],
        "created_at": job["created_at"].isoformat() if job["created_at"] else None,
        "started_at": job["started_at"].isoformat() if job["started_at"] else None,
        "finished_at": job["finished_at"].isoformat() if job["finished_at"] else None,
    }


# ── Internal helpers ─────────────────────────────────────────────────


async def _fetch_package(session: AsyncSession, pkg_id: str) -> dict:
    result = await session.execute(text(
        "SELECT pkg_id, workspace_id, proposal_id, s3_prefix, content_hash, "
        "       manifest, status, built_at, signed_at, signed_by, deployment_id "
        "  FROM deployments.deployment_packages WHERE pkg_id = :pkg"
    ), {"pkg": pkg_id})
    row = result.mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Package not found")
    return dict(row)


def _load_manifest(raw) -> dict:
    """Safely parse a manifest JSONB column that can arrive as dict or str.

    Returns an empty dict if the payload is None, malformed, or not a dict —
    callers can still navigate `.get("files", [])` without crashing the
    endpoint on historical/corrupt rows.
    """
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    try:
        loaded = json.loads(raw)
        return loaded if isinstance(loaded, dict) else {}
    except (json.JSONDecodeError, TypeError):
        logger.warning("Could not parse manifest JSON, returning empty dict")
        return {}


def _row_to_summary(r) -> dict:
    return {
        "pkg_id": str(r["pkg_id"]),
        "workspace_id": str(r["workspace_id"]),
        "proposal_id": str(r["proposal_id"]),
        "s3_prefix": r["s3_prefix"],
        "content_hash": r["content_hash"],
        "status": r["status"],
        "built_at": r["built_at"].isoformat() if r.get("built_at") else None,
        "signed_at": r["signed_at"].isoformat() if r.get("signed_at") else None,
        "signed_by": str(r["signed_by"]) if r.get("signed_by") else None,
        "deployment_id": str(r["deployment_id"]) if r.get("deployment_id") else None,
    }


def _looks_like_uuid(s: str) -> bool:
    return len(s) == 36 and s.count("-") == 4
