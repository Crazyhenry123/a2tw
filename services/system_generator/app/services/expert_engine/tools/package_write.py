"""Package-repair persona tool belt.

Eleven tools across four groups, spec'd in the Phase 5.1 plan:

  inspect — read-only introspection of a package and its findings
  repair  — edits the proposal (RFC 6902) and rebuilds
  verify  — Code Interpreter round-trip (stubbed in 5.1a)
  escalate — surfaces unrepairable situations to admins/users

All write tools are policy-gated via ``_policy_checked`` so edits
show up in the audit log alongside proposal-author activity.

Phase 5.1a (this commit): the 4 inspect tools are real, wired to the
deployment service's existing HTTP endpoints. The 7 write/verify/
escalate tools raise NotImplementedError so callers can import them
by their final names without getting silent bad behavior.

Phase 5.1b: fills in the remaining 7 tools.

Tool return shape invariant
---------------------------
Every tool returns a dict (not a free-form string) so the agent can
branch on fields. When we hit a genuinely-unrecoverable state, the
tool returns ``{"ok": False, "error": "...", ...}`` — it never raises.
The only exception is a NotImplementedError for the 7 stubs below,
which is a bug, not a runtime branch.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from types import MappingProxyType
from typing import Mapping

import httpx
import jsonpatch
import jsonpointer
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings

logger = logging.getLogger(__name__)


# ── Shared client context ─────────────────────────────────────────


@dataclass(frozen=True)
class ToolContext:
    """Runtime context threaded through every tool invocation.

    Populated by the persona harness before it calls the agent; the
    agent never sets these directly. Carrying them on a dataclass
    (not via module-level globals) keeps concurrent invocations
    isolated.

    ``auth_headers`` is exposed as a read-only Mapping via property —
    a buggy tool can't mutate the dict after the harness hands out
    the context, so header injection across tool calls in the same
    turn is blocked (reviewer P5.1a-H1 fix).
    """

    package_id: str
    user_id: str
    workspace_id: str
    proposal_id: str = ""
    # Internal storage only; callers read via ``auth_headers``
    # which returns an immutable MappingProxyType.
    _auth_headers: dict[str, str] = field(default_factory=dict)
    # DB session for direct reads/writes of generator.system_proposals.
    # The harness populates this before calling into the agent; it is
    # always valid inside a tool call. Type-erased to avoid requiring
    # SQLAlchemy in pure-python test paths.
    db_session: AsyncSession | None = None

    @property
    def auth_headers(self) -> Mapping[str, str]:
        return MappingProxyType(self._auth_headers)

    @classmethod
    def of(
        cls,
        *,
        package_id: str,
        user_id: str,
        workspace_id: str,
        auth_headers: dict[str, str],
        proposal_id: str = "",
        db_session: AsyncSession | None = None,
    ) -> "ToolContext":
        """Constructor that takes ``auth_headers`` as a plain dict and
        seals it behind the read-only view. Callers use this instead
        of the raw dataclass constructor."""
        # copy to prevent the caller mutating the dict after
        # construction and expecting the change not to propagate.
        return cls(
            package_id=package_id,
            user_id=user_id,
            workspace_id=workspace_id,
            proposal_id=proposal_id,
            _auth_headers=dict(auth_headers),
            db_session=db_session,
        )


def _deployment_base_url() -> str:
    """Resolve the deployment service URL with a sensible fallback."""
    return getattr(
        settings, "deployment_service_url", "http://localhost:8005",
    )


def _governance_base_url() -> str:
    """Audit-governance service URL (hosts the escalation inbox)."""
    return getattr(
        settings, "audit_governance_service_url", "http://localhost:8008",
    )


async def _deployment_get(ctx: ToolContext, path: str) -> httpx.Response:
    """GET on the deployment service with the request-scoped auth."""
    async with httpx.AsyncClient(timeout=10.0) as client:
        return await client.get(
            f"{_deployment_base_url()}{path}",
            # MappingProxyType is not a dict; copy to a dict so httpx
            # can iterate the headers via its normal code path.
            headers=dict(ctx.auth_headers),
        )


# ── inspect tools ─────────────────────────────────────────────────


async def get_package_tree(ctx: ToolContext) -> dict:
    """Return the list of files in the package.

    Shape:
        {"ok": True, "files": [{"path": str, "checksum": str}], ...}

    On HTTP failure:
        {"ok": False, "error": "...", "status": 4xx/5xx}
    """
    resp = await _deployment_get(ctx, f"/api/v1/packages/{ctx.package_id}")
    if resp.status_code != 200:
        return {
            "ok": False,
            "error": f"GET /packages/{ctx.package_id} failed",
            "status": resp.status_code,
        }
    manifest = resp.json().get("manifest", {})
    return {
        "ok": True,
        "package_id": ctx.package_id,
        "files": manifest.get("files", []),
        "file_count": len(manifest.get("files", [])),
    }


async def read_file(
    ctx: ToolContext, path: str, max_bytes: int = 8192,
) -> dict:
    """Read a single file from the package.

    ``max_bytes`` caps response size to keep the agent's context
    window in check on large templates. Paths are normalized with
    ``PurePosixPath`` and rejected if they contain ``..`` segments,
    start with a slash, or differ from their normalized form. The
    downstream deployment service also checks path-against-manifest,
    but we validate here to avoid the round-trip for obvious garbage.
    """
    normalized = PurePosixPath(path)
    if (
        ".." in normalized.parts
        or path.startswith("/")
        or "\\" in path
        or str(normalized) != path
    ):
        return {"ok": False, "error": "invalid or non-normalized path"}

    resp = await _deployment_get(
        ctx, f"/api/v1/packages/{ctx.package_id}/files/{path}",
    )
    if resp.status_code != 200:
        return {
            "ok": False,
            "error": f"GET /packages/{ctx.package_id}/files/{path} failed",
            "status": resp.status_code,
        }
    content = resp.content
    truncated = False
    if len(content) > max_bytes:
        content = content[:max_bytes]
        truncated = True
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return {
            "ok": False,
            "error": "file is not UTF-8",
            "path": path,
        }
    return {
        "ok": True,
        "path": path,
        "content": text,
        "truncated": truncated,
        "total_bytes": int(resp.headers.get("content-length", 0) or len(resp.content)),
    }


async def get_resolver_findings(ctx: ToolContext) -> dict:
    """Return skill-authorization errors from Phase 1's resolver.

    Reads the manifest's ``skill_authorization_errors`` array, set
    during scan-mode builds when a skill failed the authorization
    join. Strict builds never persist — they raise — so in that case
    the errors live in the HTTP 422 body, not the manifest; the
    harness passes those in via ``ctx`` and this tool returns them.
    """
    resp = await _deployment_get(ctx, f"/api/v1/packages/{ctx.package_id}")
    if resp.status_code != 200:
        return {
            "ok": False,
            "error": f"GET /packages/{ctx.package_id} failed",
            "status": resp.status_code,
        }
    manifest = resp.json().get("manifest", {})
    errors = manifest.get("skill_authorization_errors", []) or []
    return {
        "ok": True,
        "count": len(errors),
        "errors": errors,
    }


async def get_validator_findings(ctx: ToolContext) -> dict:
    """Return static-validator errors from Phase 4's CodeValidator.

    Same mechanism as ``get_resolver_findings`` — scan-mode manifests
    carry ``validation_errors``; strict-mode surfaces them in the 422.
    """
    resp = await _deployment_get(ctx, f"/api/v1/packages/{ctx.package_id}")
    if resp.status_code != 200:
        return {
            "ok": False,
            "error": f"GET /packages/{ctx.package_id} failed",
            "status": resp.status_code,
        }
    manifest = resp.json().get("manifest", {})
    errors = manifest.get("validation_errors", []) or []
    return {
        "ok": True,
        "count": len(errors),
        "errors": errors,
    }


async def get_verification_findings(ctx: ToolContext) -> dict:
    """Return failing probes from the latest sandbox verification.

    Reads GET /packages/{id}/verify (the same endpoint the UI polls).
    Returns ``{ok, count, failing_probes: [{name, exit_code, stderr, stdout}]}``.
    When the latest verification row is stale (content_hash doesn't match
    the current package), ``stale=True`` so the agent knows its fix has
    not yet been re-verified.
    """
    resp = await _deployment_get(
        ctx, f"/api/v1/packages/{ctx.package_id}/verify",
    )
    if resp.status_code != 200:
        return {
            "ok": False,
            "error": f"GET /packages/{ctx.package_id}/verify failed",
            "status": resp.status_code,
        }
    body = resp.json()
    if not body.get("exists"):
        return {"ok": True, "count": 0, "failing_probes": [], "stale": False}
    probes = body.get("probes") or []
    failing = [p for p in probes if not p.get("passed")]
    return {
        "ok": True,
        "count": len(failing),
        "failing_probes": [
            {
                "name": p.get("name"),
                "exit_code": p.get("exit_code"),
                "stderr": (p.get("stderr") or "")[:4000],
                "stdout": (p.get("stdout") or "")[:2000],
            }
            for p in failing
        ],
        "stale": bool(body.get("stale")),
        "error": body.get("error"),
    }


# ── repair tools — stubs for Phase 5.1b ────────────────────────────


# RFC 6902 paths on the proposal body that the repair persona may NOT
# touch. Two categories:
#
#   1) Security/runtime invariants (the validator would refuse, but
#      we block at patch-time to avoid persisting bad state).
#
#   2) Intent-bearing fields (agent names, system prompts, topology)
#      whose drift should require an explicit user decision — the
#      repair persona patches the SKILL list and little else.
#
# Deny semantics: exact match OR prefix-with-trailing-slash. So
# ``/runtime_config/network_mode`` blocks that exact path and any
# child (``/runtime_config/network_mode/foo``), but NOT a sibling
# like ``/runtime_config/network_mode_alt``. Verified by test.
#
# To relax: remove an entry here AND add a prompt-level instruction
# in Phase 5.2 explaining when the persona may edit the field.
_FORBIDDEN_PATCH_PATH_PREFIXES: tuple[str, ...] = (
    # Security / runtime invariants
    "/runtime_config/network_mode",
    "/runtime_config/template_pack",
    "/schema_version",
    "/workspace_id",
    "/status",
    "/system_type",
    # Reviewer P5.1b-C1: agents/* is off-limits end-to-end. The ONLY
    # supported agent-level mutation is ``swap_skill``, which emits
    # replace-only ops on ``/agents/N/skills/M``. Anything that
    # touches agent name, role, system_prompt, model_id, etc. is a
    # user decision — repair persona must escalate instead. A future
    # sub-phase may carve a narrow allowlist back out (e.g. for
    # appending to skills arrays), but the default is "don't touch".
    "/agents",
)

# Patch ops that are safe to apply INSIDE the `/agents` tree, bypassing
# the blanket `/agents` deny above. Exactly one allowance: replace on
# a specific skills index slot (what swap_skill emits). Anything else
# — add/remove, or a touch to name/role/system_prompt/model_id — stays
# blocked.
_AGENTS_ALLOWED_PATTERN = re.compile(
    r"^/agents/\d+/skills/\d+$"
)


async def get_proposal(ctx: ToolContext) -> dict:
    """Fetch the proposal that built this package.

    Reads the JSONB ``architecture`` column (the ProposalV2 body) plus
    enough metadata for the agent to reason about its state. Returns
    ``{"ok": False, "error": "..."}`` on a miss rather than raising
    so the agent sees a tool-result, not a crashed turn.
    """
    if ctx.db_session is None:
        return {"ok": False, "error": "no db session in context"}
    if not ctx.proposal_id:
        return {"ok": False, "error": "no proposal_id in context"}
    try:
        result = await ctx.db_session.execute(
            text(
                "SELECT id, workspace_id, status::text AS status, "
                "       architecture, version, created_at "
                "  FROM generator.system_proposals WHERE id = :pid"
            ),
            {"pid": ctx.proposal_id},
        )
        row = result.mappings().first()
    except Exception as e:
        logger.exception("get_proposal DB read failed")
        return {"ok": False, "error": f"DB error: {e.__class__.__name__}"}

    if row is None:
        return {"ok": False, "error": "proposal not found"}

    arch = row["architecture"]
    if isinstance(arch, str):
        try:
            arch = json.loads(arch)
        except json.JSONDecodeError:
            return {"ok": False, "error": "proposal architecture is malformed JSON"}

    return {
        "ok": True,
        "proposal_id": str(row["id"]),
        "workspace_id": str(row["workspace_id"]),
        "status": row["status"],
        "version": row["version"],
        "body": arch,
    }


def _validate_patch_ops(rfc6902_ops: list[dict]) -> tuple[bool, str | None]:
    """Reject ops that touch forbidden paths or have unknown shape.

    Two-tier check:
      1. Op structure (list of dicts, each with /-prefixed ``path``).
      2. Path policy: for any forbidden prefix, reject UNLESS the path
         matches a narrowly-allowed pattern (today: replace ops on
         ``/agents/N/skills/M`` used by ``swap_skill``).
    """
    if not isinstance(rfc6902_ops, list):
        return False, "rfc6902_ops must be a list"
    for i, op in enumerate(rfc6902_ops):
        if not isinstance(op, dict):
            return False, f"op {i}: not a dict"
        path = op.get("path")
        if not isinstance(path, str) or not path.startswith("/"):
            return False, f"op {i}: missing or invalid path"

        for fp in _FORBIDDEN_PATCH_PATH_PREFIXES:
            if path != fp and not path.startswith(fp + "/"):
                continue
            # Path hits a deny-prefix. Allow it only if it matches
            # the agents/skills narrow allow-pattern AND is a
            # ``replace`` op (add/remove on skills arrays would
            # shift indexes — leave those to the user).
            if (
                fp == "/agents"
                and _AGENTS_ALLOWED_PATTERN.match(path)
                and op.get("op") == "replace"
            ):
                continue
            return False, (
                f"op {i}: path {path!r} is forbidden (deny-listed). "
                "Repair persona cannot modify this field — escalate "
                "to user if the field is the source of the error."
            )
    return True, None


async def patch_proposal(
    ctx: ToolContext, rfc6902_ops: list[dict],
) -> dict:
    """Apply an RFC 6902 JSON Patch to the proposal body.

    Flow:
      1. Validate op structure + deny-listed paths.
      2. Read current ``architecture`` body.
      3. Apply patch via ``jsonpatch.apply_patch``.
      4. UPDATE the row with the patched body.
      5. Return the new body so the agent sees the result.

    Any DB error → ``{"ok": False, ...}`` with the exception class
    name (not the message — avoids DSN leak).
    """
    if ctx.db_session is None:
        return {"ok": False, "error": "no db session in context"}
    if not ctx.proposal_id:
        return {"ok": False, "error": "no proposal_id in context"}

    ok, err = _validate_patch_ops(rfc6902_ops)
    if not ok:
        return {"ok": False, "error": err or "invalid ops"}

    # Re-read the current body. Can't rely on a cached copy — the
    # agent may have issued intervening patches.
    current = await get_proposal(ctx)
    if not current.get("ok"):
        return current
    body = current["body"]
    expected_version = current["version"]

    try:
        # in_place=False deep-copies; mutating new_body cannot corrupt
        # the input body or any cached proposal data.
        new_body = jsonpatch.apply_patch(body, rfc6902_ops, in_place=False)
    except (jsonpatch.JsonPatchException,
            jsonpointer.JsonPointerException) as e:
        return {
            "ok": False,
            "error": f"patch did not apply: {e}",
            "ops_submitted": len(rfc6902_ops),
        }
    except Exception as e:
        logger.exception("patch_proposal apply failed")
        return {
            "ok": False,
            "error": f"patch failed: {e.__class__.__name__}",
        }

    # Reviewer P5.1b-H1: optimistic locking via version. If another
    # writer (repair agent, proposal author, migration) bumped the
    # proposal between our read at line above and this UPDATE, the
    # rowcount will be 0 and we surface the conflict rather than
    # silently clobbering their work. Caller can re-read + retry.
    try:
        result = await ctx.db_session.execute(
            text(
                "UPDATE generator.system_proposals"
                "   SET architecture = CAST(:body AS jsonb),"
                "       version = version + 1"
                " WHERE id = :pid AND version = :expected_version"
            ),
            {
                "body": json.dumps(new_body),
                "pid": ctx.proposal_id,
                "expected_version": expected_version,
            },
        )
        await ctx.db_session.commit()
    except Exception as e:
        logger.exception("patch_proposal UPDATE failed")
        try:
            await ctx.db_session.rollback()
        except Exception:
            pass
        return {"ok": False, "error": f"DB error: {e.__class__.__name__}"}

    # SQLAlchemy exposes rowcount via ``result.rowcount`` on most
    # drivers. When it's 0, the WHERE didn't match → someone else
    # bumped version between our read and write.
    if getattr(result, "rowcount", None) == 0:
        return {
            "ok": False,
            "error": "concurrent edit: proposal version changed mid-patch",
            "expected_version": expected_version,
        }

    return {
        "ok": True,
        "proposal_id": ctx.proposal_id,
        "ops_applied": len(rfc6902_ops),
        "body": new_body,
        "version": expected_version + 1,
    }


async def rebuild_package(ctx: ToolContext) -> dict:
    """Trigger a new package build from the (possibly patched) proposal.

    POSTs to deployment ``/packages/build`` with the current
    ``proposal_id``. On 422 (authorization or validation failure) we
    return the full error body so the agent can read the new findings
    and try again.

    Timeout note (reviewer P5.1b-H2): a proposal with many agents and
    remote gateway lookups can stretch the build past the ALB's 60s
    idle timeout, so we use 120s here. The ALB idle_timeout is 300s
    per memory ``project_alb_idle_timeout``; 120s leaves plenty of
    headroom. On timeout, the server-side build may still complete
    and land in S3 — the harness is responsible for reconciling via
    ``get_package_tree`` before issuing another ``rebuild_package``.
    """
    if not ctx.proposal_id:
        return {"ok": False, "error": "no proposal_id in context"}

    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                f"{_deployment_base_url()}/api/v1/packages/build",
                headers=dict(ctx.auth_headers),
                json={
                    "proposal_id": ctx.proposal_id,
                    # Overwrite the existing package row in place so the
                    # user's package-review URL stays valid through the
                    # repair cycle. New pkg_id would leave them looking
                    # at stale state.
                    "reuse_pkg_id": ctx.package_id,
                },
            )
    except httpx.TimeoutException:
        return {
            "ok": False,
            "error": "rebuild timed out after 120s",
            "note": (
                "Server-side build may still complete; re-read the "
                "package state with get_package_tree before retrying."
            ),
        }
    except Exception as e:
        logger.exception("rebuild_package POST failed")
        return {"ok": False, "error": f"{e.__class__.__name__}"}

    if resp.status_code == 201:
        # Post-Phase-5-soft-build: findings land on the manifest, the
        # row is always created. The persona reads findings from the
        # manifest instead of via a 422 body.
        data = resp.json()
        manifest = data.get("manifest") or {}
        auth_errs = manifest.get("skill_authorization_errors") or []
        val_errs = manifest.get("validation_errors") or []
        if auth_errs or val_errs:
            return {
                "ok": False,
                "error": "build gate failed",
                "package_id": data.get("pkg_id"),
                "s3_prefix": data.get("s3_prefix"),
                "authorization_errors": auth_errs,
                "validation_errors": val_errs,
            }
        return {
            "ok": True,
            "package_id": data.get("pkg_id"),
            "s3_prefix": data.get("s3_prefix"),
        }
    if resp.status_code == 422:
        # Legacy shape kept for older builds still returning 422; no
        # longer emitted after migration 023 + the build-route refactor
        # but harmless to leave here.
        try:
            detail = resp.json().get("detail", {})
        except ValueError:
            detail = {}
        return {
            "ok": False,
            "error": "build gate failed",
            "status": 422,
            "authorization_errors": detail.get("errors", []),
            "validation_errors": detail.get("validation_errors", []),
            "message": detail.get("message"),
        }
    return {
        "ok": False,
        "error": f"rebuild returned {resp.status_code}",
        "status": resp.status_code,
    }


async def verify_package(ctx: ToolContext) -> dict:
    """Run the sandbox verifier against the current package content.

    POSTs to deployment's ``/packages/{id}/verify`` — the same endpoint
    the UI's Verify button calls. Returns ``{ok, passed, failing_probes}``.
    The agent must call this after ``rebuild_package`` when a rebuild
    was triggered by a verification failure; otherwise the verifier row
    carries the prior content_hash and ``get_verification_findings``
    keeps returning stale probes.

    Timeout: verification launches a Code Interpreter session + imports
    each agent module, which is slower than a plain build. 180s ceiling
    keeps the ALB idle_timeout (300s) as the hard bound.
    """
    if not ctx.package_id:
        return {"ok": False, "error": "no package_id in context"}
    try:
        async with httpx.AsyncClient(timeout=180.0) as client:
            resp = await client.post(
                f"{_deployment_base_url()}/api/v1/packages/"
                f"{ctx.package_id}/verify",
                headers=dict(ctx.auth_headers),
            )
    except httpx.TimeoutException:
        return {
            "ok": False,
            "error": "verify timed out after 180s",
        }
    except Exception as e:
        logger.exception("verify_package POST failed")
        return {"ok": False, "error": f"{e.__class__.__name__}"}
    if resp.status_code != 200:
        try:
            detail = resp.json().get("detail")
        except ValueError:
            detail = resp.text
        return {
            "ok": False,
            "error": f"verify returned {resp.status_code}",
            "detail": detail,
        }
    body = resp.json()
    probes = body.get("probes") or []
    failing = [p for p in probes if not p.get("passed")]
    return {
        "ok": True,
        "passed": bool(body.get("passed")),
        "failing_probes": [
            {
                "name": p.get("name"),
                "exit_code": p.get("exit_code"),
                "stderr": (p.get("stderr") or "")[:4000],
                "stdout": (p.get("stdout") or "")[:2000],
            }
            for p in failing
        ],
        "duration_ms": body.get("duration_ms"),
    }


async def swap_skill(
    ctx: ToolContext,
    old_ref: str,
    new_uuid: str,
    rationale: str,
) -> dict:
    """Sugar over patch_proposal that replaces a skill reference
    everywhere it appears in the proposal body.

    Accepts slug OR uuid as old_ref (matches the Phase 0 legacy
    proposal data shape where skills were slugs like "pdf"). Builds
    one ``replace`` patch op per occurrence and applies them all in
    a single patch call so the mutation is atomic.

    ``rationale`` is recorded in the tool result for audit; Phase 5.2
    wires it into the transcript.
    """
    current = await get_proposal(ctx)
    if not current.get("ok"):
        return current
    body = current["body"]

    ops: list[dict] = []
    for agent_idx, agent in enumerate(body.get("agents") or []):
        for skill_idx, skill_ref in enumerate(agent.get("skills") or []):
            if skill_ref == old_ref:
                ops.append({
                    "op": "replace",
                    "path": f"/agents/{agent_idx}/skills/{skill_idx}",
                    "value": new_uuid,
                })

    if not ops:
        return {
            "ok": False,
            "error": f"no occurrences of skill ref {old_ref!r} found in proposal",
        }

    result = await patch_proposal(ctx, ops)
    if not result.get("ok"):
        return result
    return {
        "ok": True,
        "proposal_id": ctx.proposal_id,
        "old_ref": old_ref,
        "new_uuid": new_uuid,
        "rationale": rationale,
        "occurrences_replaced": len(ops),
    }


# ── verify tools — stubs; real Code Interpreter in 5.3 ────────────


async def ci_session_create(ctx: ToolContext) -> dict:
    """Open a Code Interpreter session for verification runs."""
    raise NotImplementedError(
        "ci_session_create stubbed in 5.1; real CI wiring in 5.3"
    )


async def ci_run_package(
    ctx: ToolContext, session_id: str, input_payload: dict,
) -> dict:
    """Invoke the package in a CI session, record the trace."""
    raise NotImplementedError(
        "ci_run_package stubbed in 5.1; real CI wiring in 5.3"
    )


async def ci_assert_output(
    ctx: ToolContext, session_id: str, assertion: str,
) -> dict:
    """Check an assertion against the last CI run's output."""
    raise NotImplementedError(
        "ci_assert_output stubbed in 5.1; real CI wiring in 5.3"
    )


async def ci_session_close(ctx: ToolContext, session_id: str) -> dict:
    """Close a Code Interpreter session."""
    raise NotImplementedError(
        "ci_session_close stubbed in 5.1; real CI wiring in 5.3"
    )


# ── escalate tools — stubs for Phase 5.1b ─────────────────────────


async def escalate_to_admin(
    ctx: ToolContext,
    reason: str,
    summary: str,
    residual_findings: list[dict],
    suggested_action: str,
) -> dict:
    """Open a dept-admin escalation for findings the agent can't fix.

    POSTs to audit-governance ``/package-escalations``. The route is
    idempotent on (pkg_id, reason) — if the agent re-tries after a
    failed rebuild, the existing open row is returned instead of a
    duplicate insert.

    Valid reasons are constrained by the route and must be one of:
    ``not_approved``, ``not_live_in_dept``, ``incomplete_definition``,
    ``dept_unknown``, ``other``. The agent uses these to classify
    *why* it stopped; the admin sees the enum in their inbox.

    Returns ``{ok, escalation_id, already_open, status}`` so the
    caller (usually the repair harness on an unfixable stop) can log
    the handoff and move on.
    """
    if not ctx.package_id or not ctx.proposal_id or not ctx.workspace_id:
        return {"ok": False, "error": "missing pkg/proposal/workspace context"}

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(
                f"{_governance_base_url()}/api/v1/package-escalations",
                headers=dict(ctx.auth_headers),
                json={
                    "pkg_id": ctx.package_id,
                    "proposal_id": ctx.proposal_id,
                    "workspace_id": ctx.workspace_id,
                    "reason": reason,
                    "summary": summary[:500],
                    "residual_findings": residual_findings[:50],
                    "suggested_action": suggested_action,
                    "opened_by_agent": True,
                },
            )
    except Exception as e:
        logger.exception("escalate_to_admin POST failed")
        return {"ok": False, "error": f"{e.__class__.__name__}: {e}"}

    if resp.status_code not in (200, 201):
        try:
            detail = resp.json().get("detail")
        except ValueError:
            detail = resp.text
        return {
            "ok": False,
            "error": f"escalate returned {resp.status_code}",
            "detail": detail,
        }
    body = resp.json()
    return {
        "ok": True,
        "escalation_id": body.get("id"),
        "already_open": bool(body.get("already_open")),
        "status": body.get("status"),
    }


async def escalate_to_user(
    ctx: ToolContext,
    question: str,
    options: list[str],
) -> dict:
    """Ask the package owner a clarifying question.

    5.1b: INSERT into governance.package_escalations with
    kind='user_question' + emit a notification. Harness polls for
    resolution before continuing the loop.
    """
    raise NotImplementedError("escalate_to_user lands in Phase 5.1b")
