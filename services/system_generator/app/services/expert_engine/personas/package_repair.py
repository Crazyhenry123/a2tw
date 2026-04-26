"""Package-repair persona — harness + loop (Phase 5.2a).

The loop is deliberately small. Per the design checkpoint:

  * Sonnet 4.6 as primary, Opus 4.7 as plateau adjudicator.
  * 6 invariants in the system prompt (see SYSTEM_PROMPT).
  * Hard stops: MAX_TURNS=12, MAX_REPAIR_ITERATIONS=3. Monotonicity
    check: each iteration must strictly reduce the total finding
    count, else the loop ends.
  * Soft cost warning at $0.50 (cost_tracker). No hard budget cap.
  * CI runs + escalation tools are omitted from 5.2a — they're
    stubs in ``package_write`` and wired in 5.1c / 5.3.

5.2a covers the in-process loop + tests with mocked Strands
responses. 5.2b wraps this in a Redis-backed worker + HTTP routes.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Callable

from app.services.expert_engine.cost_tracker import CostTracker
from app.services.expert_engine.tools import package_write as pw
from app.services.expert_engine.tools.strands_bindings import (
    build_repair_toolset,
)

logger = logging.getLogger(__name__)


# ── Budget knobs ─────────────────────────────────────────────────

MAX_TURNS = 12
MAX_REPAIR_ITERATIONS = 3

DEFAULT_PRIMARY_MODEL = "us.anthropic.claude-sonnet-4-6"
DEFAULT_ADJUDICATOR_MODEL = "us.anthropic.claude-opus-4-7"

# Plateau detection: if ``_total_findings_count`` hasn't dropped
# across this many consecutive iterations, hand off to Opus.
PLATEAU_THRESHOLD = 2


# ── System prompt — the 6 invariants, baked in ───────────────────

SYSTEM_PROMPT = """\
You are the A2TW package-repair agent. Your job is to fix a failed
package build by making minimal, auditable edits to its proposal
and rebuilding. You operate on one package at a time.

HARD INVARIANTS (violation = immediate loop termination):

  1. Only use the `repair_*` tools provided. If no tool fits the
     situation, stop and surface the problem; do not invent tools
     or speculate about proposal fields you can't read.

  2. After any `repair_patch_proposal` or `repair_swap_skill` call,
     you MUST call `repair_rebuild_package` next, then
     `repair_get_resolver_findings` + `repair_get_validator_findings`
     to see the new state, BEFORE another patch. No back-to-back
     patches without a verification cycle in between.

  3. Monotonicity. Each iteration (patch → rebuild → check) must
     strictly reduce the total finding count. If a cycle doesn't
     reduce the count, stop. Don't thrash through alternate
     approaches — the harness will hand off to the adjudicator
     model if it thinks a fresh look helps.

  4. Escalate, don't attempt, on these failure reasons (they need a
     human, not code):
       - not_approved          (skill owner must submit for approval)
       - not_live_in_dept      (dept admin must select the skill)
       - incomplete_definition (skill has empty prompt_template)
       - dept_unknown          (workspace has no resolvable dept)
     If ALL remaining findings are unfixable, stop and say so in
     your final summary.

  5. Budget-aware: if the harness has indicated budget is tight,
     prefer to stop + summarize over one more patch attempt. (In
     5.2a the harness doesn't enforce budget — this is forward-
     looking and still good practice.)

  6. You may ONLY edit `/agents/N/skills/M` slots (via swap_skill
     or replace-op patches). Agent names, roles, system_prompts,
     model_ids, topology, and runtime_config immutables are
     OFF-LIMITS — the patch layer will reject them. Don't waste
     tokens trying.

WORKFLOW FOR EACH ITERATION:

  1. Read findings (resolver + validator).
  2. For each not_uuid/not_found: is there an authorized skill in the
     dept whose name matches the slug? If yes, swap_skill. If no,
     stop and say "no authorized replacement found".
  3. Rebuild.
  4. Re-read findings. If count didn't drop, stop.

End your turn with a concise status message (1–2 sentences) so
the human watching the transcript knows what you just did.
"""


# ── Public outcome shape ─────────────────────────────────────────


@dataclass(frozen=True)
class RepairOutcome:
    """Result of one run of the repair persona against one package.

    Same shape as the 5.0 skeleton declaration — 5.2a fills every
    field now.
    """

    success: bool
    iterations: int = 0
    patches: list[dict] = field(default_factory=list)
    final_findings: list[dict] = field(default_factory=list)
    ci_runs: list[dict] = field(default_factory=list)
    budget_spent: dict[str, Any] = field(default_factory=dict)
    escalations: list[dict] = field(default_factory=list)
    transcript: list[dict] = field(default_factory=list)
    stopped_reason: str = ""

    def to_dict(self) -> dict:
        return {
            "success": self.success,
            "iterations": self.iterations,
            "patches": self.patches,
            "final_findings": self.final_findings,
            "ci_runs": self.ci_runs,
            "budget_spent": self.budget_spent,
            "escalations": self.escalations,
            "transcript": self.transcript,
            "stopped_reason": self.stopped_reason,
        }


# ── Harness helpers ──────────────────────────────────────────────


_UNFIXABLE_REASONS = frozenset({
    "not_approved",
    "not_live_in_dept",
    "incomplete_definition",
    "dept_unknown",
})


async def _current_findings(ctx: pw.ToolContext) -> tuple[list[dict], list[dict]]:
    """Pull resolver + validator findings from the current package."""
    res = await pw.get_resolver_findings(ctx)
    val = await pw.get_validator_findings(ctx)
    return (
        res.get("errors", []) if res.get("ok") else [],
        val.get("errors", []) if val.get("ok") else [],
    )


def _total_findings_count(resolver: list[dict], validator: list[dict]) -> int:
    return len(resolver) + len(validator)


def _all_unfixable(resolver: list[dict]) -> bool:
    """True if every resolver finding is one the agent can't repair.

    Validator findings are always considered fixable by the persona
    (they're code-level — py_compile, json, ruff), so we only check
    the resolver side.
    """
    if not resolver:
        return False
    return all(f.get("reason") in _UNFIXABLE_REASONS for f in resolver)


# ── Agent factory (swappable for tests) ──────────────────────────


def _default_agent_factory(
    *, model_id: str, tools: list[Callable], system_prompt: str,
):
    """Real Strands Agent — imported lazily so unit tests can run
    without the SDK available."""
    from strands import Agent  # type: ignore[import-not-found]
    from strands.agent.conversation_manager import SlidingWindowConversationManager  # type: ignore[import-not-found]

    # Model builder matches the legacy engine's ``create_model``
    # helper. Kept local to avoid pulling the whole legacy module.
    from app.services.bedrock_client import create_model
    return Agent(
        model=create_model(model_id),
        system_prompt=system_prompt,
        tools=tools,
        conversation_manager=SlidingWindowConversationManager(window_size=20),
        callback_handler=None,
    )


# ── Main entry point ─────────────────────────────────────────────


async def run(
    *,
    package_id: str,
    proposal_id: str,
    workspace_id: str,
    user_id: str,
    auth_headers: dict[str, str],
    db_session,
    primary_model: str = DEFAULT_PRIMARY_MODEL,
    adjudicator_model: str = DEFAULT_ADJUDICATOR_MODEL,
    # Test seam: swap the Strands Agent constructor.
    _agent_factory: Callable[..., Any] | None = None,
    # Test seam: a pre-computed initial "user message" the harness
    # would otherwise assemble from findings. When None we read live.
    _initial_user_message: str | None = None,
    # Test seam: on_progress(step_name, details) is called after each
    # iteration so 5.2b's worker can persist to repair_jobs.progress.
    on_progress: Callable[[str, dict], None] | None = None,
) -> RepairOutcome:
    """Run the package-repair loop. Returns a structured outcome."""
    ctx = pw.ToolContext.of(
        package_id=package_id,
        user_id=user_id,
        workspace_id=workspace_id,
        auth_headers=auth_headers,
        proposal_id=proposal_id,
        db_session=db_session,
    )

    tracker = CostTracker()
    transcript: list[dict] = []
    patches_applied: list[dict] = []

    def _emit(step: str, details: dict) -> None:
        """Update transcript + invoke the caller's progress hook."""
        entry = {"step": step, **details}
        transcript.append(entry)
        if on_progress:
            try:
                on_progress(step, entry)
            except Exception:
                logger.exception("on_progress callback raised; ignoring")

    # ── Initial state ───────────────────────────────────────────
    resolver, validator = await _current_findings(ctx)
    total = _total_findings_count(resolver, validator)
    _emit("start", {
        "resolver_count": len(resolver),
        "validator_count": len(validator),
        "total": total,
    })

    if total == 0:
        return RepairOutcome(
            success=True,
            iterations=0,
            final_findings=[],
            budget_spent=tracker.report(),
            transcript=transcript,
            stopped_reason="no findings to repair",
        )

    if _all_unfixable(resolver):
        _emit("unfixable", {"resolver_reasons": [f.get("reason") for f in resolver]})
        return RepairOutcome(
            success=False,
            iterations=0,
            final_findings=resolver + validator,
            budget_spent=tracker.report(),
            transcript=transcript,
            stopped_reason="all findings require human intervention",
        )

    # ── Repair loop ─────────────────────────────────────────────
    factory = _agent_factory or _default_agent_factory
    tools = build_repair_toolset(ctx)
    current_model = primary_model
    plateau_streak = 0

    for iteration in range(1, MAX_REPAIR_ITERATIONS + 1):
        previous_total = total
        previous_proposal = await pw.get_proposal(ctx)
        agent = factory(
            model_id=current_model,
            tools=tools,
            system_prompt=SYSTEM_PROMPT,
        )

        # Build the user message from the current findings snapshot.
        user_msg = _initial_user_message if iteration == 1 and _initial_user_message else _build_user_message(
            resolver, validator, iteration,
        )

        try:
            result = agent(user_msg)
        except Exception as e:
            logger.exception("Strands agent call failed")
            _emit("agent_error", {"error": str(e)})
            return RepairOutcome(
                success=False,
                iterations=iteration - 1,
                patches=patches_applied,
                final_findings=resolver + validator,
                budget_spent=tracker.report(),
                transcript=transcript,
                stopped_reason=f"agent error: {e.__class__.__name__}",
            )

        # Strands's result carries a usage-style object on `result.metrics`
        # (input/output/cache tokens). Normalize shape across SDK versions.
        usage = _extract_usage(result)
        if usage is not None:
            tracker.record(usage=usage, model_id=current_model)

        # Pull the new findings + record any proposal diff as a patch.
        resolver, validator = await _current_findings(ctx)
        total = _total_findings_count(resolver, validator)
        current_proposal = await pw.get_proposal(ctx)
        if previous_proposal.get("ok") and current_proposal.get("ok"):
            if previous_proposal.get("body") != current_proposal.get("body"):
                patches_applied.append({
                    "iteration": iteration,
                    "model": current_model,
                    # Keep patches reviewable by logging old/new side by side
                    # via diff at the UI layer — we don't compute the diff here.
                    "body_changed": True,
                })

        _emit("iteration_end", {
            "iteration": iteration,
            "model": current_model,
            "resolver_count": len(resolver),
            "validator_count": len(validator),
            "total": total,
            "previous_total": previous_total,
            "usd_so_far": tracker.usd,
        })

        if total == 0:
            return RepairOutcome(
                success=True,
                iterations=iteration,
                patches=patches_applied,
                final_findings=[],
                budget_spent=tracker.report(),
                transcript=transcript,
                stopped_reason="all findings resolved",
            )

        if _all_unfixable(resolver):
            return RepairOutcome(
                success=False,
                iterations=iteration,
                patches=patches_applied,
                final_findings=resolver + validator,
                budget_spent=tracker.report(),
                transcript=transcript,
                stopped_reason="remaining findings require human intervention",
            )

        # Monotonicity: no reduction = plateau. Track consecutive hits.
        if total >= previous_total:
            plateau_streak += 1
        else:
            plateau_streak = 0

        if plateau_streak >= PLATEAU_THRESHOLD and current_model != adjudicator_model:
            _emit("handoff_to_adjudicator", {"plateau_streak": plateau_streak})
            current_model = adjudicator_model
            plateau_streak = 0  # give Opus its own plateau budget
            continue

        if plateau_streak >= PLATEAU_THRESHOLD and current_model == adjudicator_model:
            _emit("plateau_stop", {"plateau_streak": plateau_streak})
            return RepairOutcome(
                success=False,
                iterations=iteration,
                patches=patches_applied,
                final_findings=resolver + validator,
                budget_spent=tracker.report(),
                transcript=transcript,
                stopped_reason="plateau after adjudicator: no progress",
            )

    # Fell out of the loop without success — MAX_REPAIR_ITERATIONS hit.
    _emit("max_iterations", {"iterations": MAX_REPAIR_ITERATIONS})
    return RepairOutcome(
        success=False,
        iterations=MAX_REPAIR_ITERATIONS,
        patches=patches_applied,
        final_findings=resolver + validator,
        budget_spent=tracker.report(),
        transcript=transcript,
        stopped_reason=(
            f"hit MAX_REPAIR_ITERATIONS ({MAX_REPAIR_ITERATIONS}) "
            "without resolving all findings"
        ),
    )


def _build_user_message(
    resolver: list[dict], validator: list[dict], iteration: int,
) -> str:
    """Format the current state as a single user-turn message.

    The LLM reads this as the task for this iteration. Findings are
    rendered compactly — the agent can drill in via tools if it
    wants full context.
    """
    parts = [
        f"Repair iteration {iteration}. Current findings:",
        "",
        f"Resolver ({len(resolver)}):",
    ]
    for f in resolver[:20]:
        parts.append(
            f"  - skill_ref={f.get('skill_ref')!r} "
            f"reason={f.get('reason')!r} "
            f"agent={f.get('agent_name')!r}"
        )
    if len(resolver) > 20:
        parts.append(f"  ... {len(resolver) - 20} more")
    parts.append("")
    parts.append(f"Validator ({len(validator)}):")
    for f in validator[:20]:
        parts.append(
            f"  - path={f.get('path')!r} rule={f.get('rule')} "
            f"line={f.get('line')} msg={f.get('message')!r}"
        )
    if len(validator) > 20:
        parts.append(f"  ... {len(validator) - 20} more")
    parts.append("")
    parts.append(
        "Analyze, swap/patch where fixable, rebuild, and confirm the "
        "finding count decreased. End with a 1-2 sentence status."
    )
    return "\n".join(parts)


def _extract_usage(result: Any) -> dict | None:
    """Pull the usage block off a Strands agent result.

    Strands v1.x exposes ``AgentResult.metrics`` as an
    ``EventLoopMetrics`` dataclass whose ``accumulated_usage`` is a
    Bedrock-style TypedDict with camelCase keys
    (``inputTokens``, ``outputTokens``, ``cacheReadInputTokens``,
    ``cacheWriteInputTokens``). Older code paths and the Anthropic SDK
    use snake_case (``input_tokens`` etc.). Accept both shapes so we
    never silently report $0 spend after a real model call.

    Returns the snake_case dict the cost tracker expects; missing
    counts default to 0 (never guess).
    """
    if result is None:
        return None
    metrics = getattr(result, "metrics", None)
    usage = None
    if metrics is not None:
        # accumulated_usage is the authoritative total across cycles;
        # fall back to per-cycle ``usage`` on older Strands shapes.
        usage = (
            getattr(metrics, "accumulated_usage", None)
            or getattr(metrics, "usage", None)
        )
    if usage is None:
        usage = getattr(result, "usage", None)
    if usage is None:
        return None

    def _get(*keys: str) -> int:
        """Read the first key that resolves, tolerating dict vs attr."""
        for k in keys:
            if isinstance(usage, dict):
                v = usage.get(k)
            else:
                v = getattr(usage, k, None)
            if v:
                return int(v)
        return 0

    return {
        # Try snake_case first (Anthropic SDK / older Strands), then
        # the Bedrock camelCase Strands actually emits today.
        "input_tokens": _get("input_tokens", "inputTokens"),
        "output_tokens": _get("output_tokens", "outputTokens"),
        "cache_creation_input_tokens": _get(
            "cache_creation_input_tokens", "cacheWriteInputTokens",
        ),
        "cache_read_input_tokens": _get(
            "cache_read_input_tokens", "cacheReadInputTokens",
        ),
    }
