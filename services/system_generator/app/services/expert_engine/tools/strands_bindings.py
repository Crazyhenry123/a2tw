"""Wrap the package-repair tool functions as Strands @tool callables.

The underlying tools in ``package_write`` are async coroutines taking
a ``ToolContext`` as their first arg. Strands ``@tool`` supports
``async def`` functions directly — at invocation time it awaits them
on its own event loop. We use that path; no ``asyncio.run`` or
``asyncio.to_thread`` gymnastics. (Earlier 5.2a draft used
``asyncio.run`` — the reviewer correctly flagged it as a CRITICAL
runtime crash risk because Strands calls tools from inside a running
loop.)

One binding module per persona keeps the wrap logic reviewable in
isolation — the underlying tools stay testable as pure async.
"""

from __future__ import annotations

import json
import logging
from typing import Callable

from strands import tool

from app.services.expert_engine.tools import package_write as pw

logger = logging.getLogger(__name__)


def build_repair_toolset(ctx: pw.ToolContext) -> list[Callable]:
    """Return the Strands-compatible tools bound to this repair job's
    ``ToolContext``.

    Every tool name the LLM sees is prefixed ``repair_`` so audit
    logs (Phase 5.4) can distinguish repair-persona calls from
    proposal-author calls in a shared trace.

    JSON strings are returned (not dicts) because Strands serializes
    tool results into the model's message history as strings; we
    serialize once with ``json.dumps`` for deterministic formatting.
    """

    def _as_json(result: dict) -> str:
        return json.dumps(result, ensure_ascii=False, sort_keys=True)

    # ── inspect ──────────────────────────────────────────────────

    @tool(
        name="repair_get_package_tree",
        description=(
            "List every file in the package under repair, with path + "
            "checksum. Call this first to orient yourself before any "
            "other tool."
        ),
    )
    async def repair_get_package_tree() -> str:
        return _as_json(await pw.get_package_tree(ctx))

    @tool(
        name="repair_read_file",
        description=(
            "Read one file from the package under repair. Paths must be "
            "pack-relative (no '..', no leading '/'). Max 8 KiB of "
            "content returned per call — larger files are truncated."
        ),
    )
    async def repair_read_file(path: str) -> str:
        return _as_json(await pw.read_file(ctx, path))

    @tool(
        name="repair_get_resolver_findings",
        description=(
            "Return skill-authorization errors from the build. Each "
            "item has {skill_ref, reason, hint, agent_name}. "
            "Reasons: not_uuid, not_found, not_approved, "
            "not_live_in_dept, incomplete_definition, dept_unknown."
        ),
    )
    async def repair_get_resolver_findings() -> str:
        return _as_json(await pw.get_resolver_findings(ctx))

    @tool(
        name="repair_get_validator_findings",
        description=(
            "Return static-validation errors from the build: "
            "py_compile, ruff, json parse, SKILL.md frontmatter."
        ),
    )
    async def repair_get_validator_findings() -> str:
        return _as_json(await pw.get_validator_findings(ctx))

    @tool(
        name="repair_get_verification_findings",
        description=(
            "Return failing sandbox probes from the latest Code "
            "Interpreter verification run. Each probe is "
            "{name, exit_code, stderr, stdout}. Use this to diagnose "
            "runtime errors (IndentationError, ModuleNotFoundError, "
            "import-time exceptions) that pass static validation but "
            "fail when the package actually executes. After any edit, "
            "call `repair_rebuild_package` to regenerate the package "
            "— verification re-runs on the new content."
        ),
    )
    async def repair_get_verification_findings() -> str:
        return _as_json(await pw.get_verification_findings(ctx))

    # ── repair ───────────────────────────────────────────────────

    @tool(
        name="repair_get_proposal",
        description=(
            "Return the current proposal body (the ProposalV2 dict). "
            "Use this before patch_proposal so you know what you're "
            "editing; body shape may have changed since the last build."
        ),
    )
    async def repair_get_proposal() -> str:
        return _as_json(await pw.get_proposal(ctx))

    @tool(
        name="repair_patch_proposal",
        description=(
            "Apply an RFC 6902 JSON Patch to the proposal. `ops` is a "
            "JSON-encoded list of {op, path, value} objects. You MAY "
            "only touch `/agents/N/skills/M` (replace only) and a "
            "handful of safe top-level fields — agent names, prompts, "
            "topology, runtime_config.network_mode, schema_version and "
            "status are DENIED. Use `repair_swap_skill` for skill "
            "replacements instead of constructing patches by hand when "
            "possible."
        ),
    )
    async def repair_patch_proposal(ops: str) -> str:
        try:
            parsed = json.loads(ops)
        except json.JSONDecodeError as e:
            return _as_json({
                "ok": False,
                "error": f"ops must be valid JSON: {e.msg}",
            })
        return _as_json(await pw.patch_proposal(ctx, parsed))

    @tool(
        name="repair_swap_skill",
        description=(
            "Replace every occurrence of `old_ref` in the proposal's "
            "agent skill lists with `new_uuid`. Use this to fix "
            "`not_uuid` findings (old_ref is the slug, new_uuid is the "
            "authorized UUID you verified belongs to the dept). "
            "`rationale` is recorded for audit."
        ),
    )
    async def repair_swap_skill(old_ref: str, new_uuid: str, rationale: str) -> str:
        return _as_json(await pw.swap_skill(ctx, old_ref, new_uuid, rationale))

    @tool(
        name="repair_rebuild_package",
        description=(
            "Trigger a new package build from the current proposal. "
            "Returns the new package id on success or 422-style "
            "findings on failure. After any proposal patch you MUST "
            "call this + re-check findings before attempting another "
            "patch (no back-to-back patches without verification). "
            "If your run has verifier findings, follow this with "
            "`repair_verify_package` before reading "
            "`repair_get_verification_findings` — a rebuild changes "
            "the content_hash and invalidates the prior sandbox row."
        ),
    )
    async def repair_rebuild_package() -> str:
        return _as_json(await pw.rebuild_package(ctx))

    @tool(
        name="repair_verify_package",
        description=(
            "Run the sandbox verifier on the current package and "
            "return {ok, passed, failing_probes}. Call this AFTER "
            "`repair_rebuild_package` whenever the original findings "
            "included verifier (runtime) failures — the verifier row "
            "is keyed to content_hash, so a rebuild invalidates any "
            "prior verification. `repair_get_verification_findings` "
            "alone will return stale (pre-rebuild) probes until this "
            "is called."
        ),
    )
    async def repair_verify_package() -> str:
        return _as_json(await pw.verify_package(ctx))

    @tool(
        name="repair_escalate_to_admin",
        description=(
            "Hand off to a human (dept admin) when a finding cannot "
            "be resolved by any repair action. Use this ONLY for "
            "the unfixable reasons — `not_approved`, `not_live_in_dept`, "
            "`incomplete_definition`, `dept_unknown`. Don't escalate "
            "validator findings or verifier probe failures (both are "
            "your job to fix). Provide a one-line `summary`, the full "
            "`residual_findings` list (copy from the findings tool "
            "output), and a concrete `suggested_action` the admin "
            "can act on (e.g., 'approve skill pdf for dept Engineering'). "
            "Returns {ok, escalation_id, already_open}. Idempotent on "
            "(pkg, reason) — safe to call again after a retry."
        ),
    )
    async def repair_escalate_to_admin(
        reason: str,
        summary: str,
        residual_findings: str,
        suggested_action: str,
    ) -> str:
        try:
            parsed_findings = json.loads(residual_findings)
            if not isinstance(parsed_findings, list):
                parsed_findings = []
        except (json.JSONDecodeError, TypeError):
            parsed_findings = []
        return _as_json(await pw.escalate_to_admin(
            ctx, reason, summary, parsed_findings, suggested_action,
        ))

    # Note: escalation tools + CI tools are excluded from the toolset
    # here because they're still stubs (NotImplementedError). They'll
    # be added in 5.1c / 5.3 when the backing implementations land.

    return [
        repair_get_package_tree,
        repair_read_file,
        repair_get_resolver_findings,
        repair_get_validator_findings,
        repair_get_verification_findings,
        repair_get_proposal,
        repair_patch_proposal,
        repair_swap_skill,
        repair_rebuild_package,
        repair_verify_package,
        repair_escalate_to_admin,
    ]
