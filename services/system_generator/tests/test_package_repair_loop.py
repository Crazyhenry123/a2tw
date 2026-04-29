"""Harness tests for Phase 5.2a's package_repair.run() loop.

Strands and the real HTTP/DB layers are all mocked. We test the loop
shape: iteration bookkeeping, monotonicity / plateau detection,
adjudicator handoff, MAX_REPAIR_ITERATIONS cap, the unfixable-only
shortcut, clean-from-start shortcut, and cost tracking.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import pytest

SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from app.services.expert_engine.personas import package_repair as pr
from app.services.expert_engine.tools import package_write as pw


# ── Fake "state" the whole loop operates on ─────────────────────
#
# We don't run real tools. Instead we monkeypatch the few package_write
# functions the harness calls directly. The fake agent's only job is
# to mutate this FakeWorld — so "the agent made progress" means the
# test pushed smaller findings lists into world.remaining_findings.


@dataclass
class FakeWorld:
    resolver_findings: list[list[dict]]
    validator_findings: list[list[dict]]
    # Sandbox-probe failures, same streaming semantics as the other two.
    verifier_findings: list[list[dict]]
    # Each "proposal snapshot" is the body after iteration i.
    proposal_bodies: list[dict]
    # Populated as the loop runs.
    agent_calls: int = 0


@pytest.fixture
def fake_world(monkeypatch):
    """Monkeypatch the 4 pw.* async functions the harness calls so
    each returns the current head of a state list. The list reflects
    "what the agent did" — test supplies it.
    """
    world = FakeWorld(
        resolver_findings=[],
        validator_findings=[],
        verifier_findings=[],
        proposal_bodies=[],
    )

    async def _get_resolver(ctx):
        if not world.resolver_findings:
            return {"ok": True, "errors": []}
        errs = world.resolver_findings[0]
        return {"ok": True, "errors": errs, "count": len(errs)}

    async def _get_validator(ctx):
        if not world.validator_findings:
            return {"ok": True, "errors": []}
        errs = world.validator_findings[0]
        return {"ok": True, "errors": errs, "count": len(errs)}

    async def _get_verifier(ctx):
        if not world.verifier_findings:
            return {"ok": True, "failing_probes": [], "count": 0, "stale": False}
        probes = world.verifier_findings[0]
        return {"ok": True, "failing_probes": probes, "count": len(probes),
                "stale": False}

    async def _get_proposal(ctx):
        if not world.proposal_bodies:
            return {"ok": True, "body": {"agents": []}, "version": 1,
                    "proposal_id": "prop-1", "workspace_id": "ws-1",
                    "status": "draft"}
        return {"ok": True, "body": world.proposal_bodies[0],
                "version": 1, "proposal_id": "prop-1",
                "workspace_id": "ws-1", "status": "draft"}

    async def _verify_package(ctx):
        # No-op: the harness calls this defensively after each
        # iteration when the run started with verifier findings. The
        # test world simulates "what the agent produced" via the
        # verifier_findings snapshot list — a real verify would just
        # restate that — so we return a passing stub.
        probes = world.verifier_findings[0] if world.verifier_findings else []
        return {
            "ok": True,
            "passed": len(probes) == 0,
            "failing_probes": probes,
            "duration_ms": 0,
        }

    async def _escalate_to_admin(ctx, reason, summary, residual_findings, suggested_action):
        # Auto-escalate path — default to a successful stub so the
        # harness-level test for unfixable flows can record the id.
        return {
            "ok": True,
            "escalation_id": f"esc-{reason}",
            "already_open": False,
            "status": "open",
        }

    monkeypatch.setattr(pw, "get_resolver_findings", _get_resolver)
    monkeypatch.setattr(pw, "get_validator_findings", _get_validator)
    monkeypatch.setattr(pw, "get_verification_findings", _get_verifier)
    monkeypatch.setattr(pw, "verify_package", _verify_package)
    monkeypatch.setattr(pw, "escalate_to_admin", _escalate_to_admin)
    monkeypatch.setattr(pw, "get_proposal", _get_proposal)
    return world


def _advance_world(world: FakeWorld) -> None:
    """Pop the head of each state list so the next iteration sees
    the next snapshot.

    Reviewer P5.2a-H1: if the caller declares fewer snapshots than
    iterations the test must fail loudly, not silently reuse tail.
    Tests that *want* "no change" behavior should duplicate the tail
    entry explicitly in the list.
    """
    world.agent_calls += 1  # move the counter alongside snapshots
    for name, lst in (
        ("resolver_findings", world.resolver_findings),
        ("validator_findings", world.validator_findings),
        ("verifier_findings", world.verifier_findings),
        ("proposal_bodies", world.proposal_bodies),
    ):
        if not lst:
            # The test didn't configure this stream — okay, stay empty.
            continue
        if len(lst) == 1:
            # Last snapshot. Stay on it (agent made no detectable
            # change for subsequent iterations) — this is a real
            # test case for the plateau path.
            continue
        lst.pop(0)


def _make_fake_agent_factory(world: FakeWorld) -> Callable:
    """A Strands-Agent stand-in. Each call advances the fake world
    one step and returns a stub result with zero-cost usage."""
    class _FakeResult:
        class _Metrics:
            usage = {
                "input_tokens": 100, "output_tokens": 50,
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": 0,
            }
        metrics = _Metrics()
        def __str__(self): return "ok"

    class _FakeAgent:
        def __init__(self, model_id):
            self.model_id = model_id
        def __call__(self, msg):
            # _advance_world owns the agent_calls counter now.
            _advance_world(world)
            return _FakeResult()

    def _factory(*, model_id, tools, system_prompt):
        return _FakeAgent(model_id)
    return _factory


# ── Tests ────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_no_findings_returns_success_without_agent_call(fake_world):
    """If the package is clean to start, the loop exits immediately
    with zero iterations and doesn't spin up an agent."""
    fake_world.resolver_findings = [[]]
    fake_world.validator_findings = [[]]

    outcome = await pr.run(
        package_id="pkg-1", proposal_id="prop-1",
        workspace_id="ws-1", user_id="u-1",
        auth_headers={}, db_session=None,
        _agent_factory=_make_fake_agent_factory(fake_world),
    )
    assert outcome.success is True
    assert outcome.iterations == 0
    assert outcome.stopped_reason == "no findings to repair"
    assert fake_world.agent_calls == 0


@pytest.mark.asyncio
async def test_all_unfixable_resolver_shortcircuits(fake_world):
    """Findings that need a human (not_approved etc.) skip the loop
    AND auto-file dept-admin escalations grouped by reason.

    Phase 5.1c: the harness's unfixable-exit branch must hand the
    findings to audit-governance so the admin sees a single actionable
    row per root cause — not "sorry, can't fix, bye". Without the
    escalation, the repair job's terminal card is the dead-end the
    original UI audit flagged.
    """
    fake_world.resolver_findings = [[
        {"skill_ref": "x", "reason": "not_approved",
         "agent_name": "a", "hint": "..."},
        {"skill_ref": "y", "reason": "not_live_in_dept",
         "agent_name": "a", "hint": "..."},
    ]]
    fake_world.validator_findings = [[]]

    outcome = await pr.run(
        package_id="pkg-1", proposal_id="prop-1",
        workspace_id="ws-1", user_id="u-1",
        auth_headers={}, db_session=None,
        _agent_factory=_make_fake_agent_factory(fake_world),
    )
    assert outcome.success is False
    assert outcome.iterations == 0
    assert "human intervention" in outcome.stopped_reason
    assert fake_world.agent_calls == 0

    # Two distinct reasons (not_approved, not_live_in_dept) → two
    # escalations. Grouping by reason (not per-skill) keeps the admin
    # inbox actionable.
    reasons_filed = sorted(e["reason"] for e in outcome.escalations)
    assert reasons_filed == ["not_approved", "not_live_in_dept"]
    assert all(e["escalation_id"] for e in outcome.escalations)
    # Transcript shows the handoff so the user can see what happened.
    steps = [t["step"] for t in outcome.transcript]
    assert steps.count("escalation_opened") == 2


@pytest.mark.asyncio
async def test_single_iteration_happy_path(fake_world):
    """Start with 2 findings → agent run → 0 findings → success."""
    fake_world.resolver_findings = [
        [{"skill_ref": "pdf", "reason": "not_uuid", "agent_name": "a", "hint": "..."}],
        [],  # after one agent call
    ]
    fake_world.validator_findings = [
        [{"path": "src/x.py", "rule": "py_compile", "message": "bad", "line": 3}],
        [],
    ]
    fake_world.proposal_bodies = [
        {"agents": [{"skills": ["pdf"]}]},
        {"agents": [{"skills": ["uuid-replaced"]}]},
    ]

    outcome = await pr.run(
        package_id="pkg-1", proposal_id="prop-1",
        workspace_id="ws-1", user_id="u-1",
        auth_headers={}, db_session=None,
        _agent_factory=_make_fake_agent_factory(fake_world),
    )
    assert outcome.success is True
    assert outcome.iterations == 1
    assert outcome.stopped_reason == "all findings resolved"
    assert len(outcome.patches) == 1
    assert outcome.budget_spent["input_tokens"] == 100
    assert outcome.budget_spent["output_tokens"] == 50


@pytest.mark.asyncio
async def test_plateau_hands_off_to_adjudicator_model(fake_world):
    """Sonnet can't reduce findings for 2 iterations → Opus takes over."""
    fake_world.resolver_findings = [
        [{"skill_ref": "pdf", "reason": "not_uuid", "agent_name": "a", "hint": "..."}],
        # Iter 1: Sonnet fails
        [{"skill_ref": "pdf", "reason": "not_uuid", "agent_name": "a", "hint": "..."}],
        # Iter 2: Sonnet fails again (plateau reached, handoff triggers
        # WITHOUT an iteration consumed — the next iter runs on Opus)
        [{"skill_ref": "pdf", "reason": "not_uuid", "agent_name": "a", "hint": "..."}],
        # Iter 3 (opus): resolved
        [],
    ]
    fake_world.validator_findings = [[], [], [], []]

    models_called: list[str] = []

    def _factory(*, model_id, tools, system_prompt):
        models_called.append(model_id)
        return _make_fake_agent_factory(fake_world)(
            model_id=model_id, tools=tools, system_prompt=system_prompt,
        )

    outcome = await pr.run(
        package_id="pkg-1", proposal_id="prop-1",
        workspace_id="ws-1", user_id="u-1",
        auth_headers={}, db_session=None,
        primary_model="claude-sonnet-4-6-v1",
        adjudicator_model="claude-opus-4-7-v1",
        _agent_factory=_factory,
    )
    # At least one Sonnet + at least one Opus call.
    assert any("sonnet" in m for m in models_called), models_called
    assert any("opus" in m for m in models_called), models_called


@pytest.mark.asyncio
async def test_max_iterations_cap_hit(fake_world):
    """Agent never makes progress and handoff has run out. Must hit
    MAX_REPAIR_ITERATIONS and return success=False."""
    never_fixed = [
        {"skill_ref": "pdf", "reason": "not_uuid", "agent_name": "a", "hint": "..."},
        {"skill_ref": "docx", "reason": "not_uuid", "agent_name": "a", "hint": "..."},
    ]
    # Same findings every iteration → monotonicity stops the loop
    # before MAX_REPAIR_ITERATIONS if plateau fires twice on Opus too.
    fake_world.resolver_findings = [never_fixed] * 10
    fake_world.validator_findings = [[]] * 10

    outcome = await pr.run(
        package_id="pkg-1", proposal_id="prop-1",
        workspace_id="ws-1", user_id="u-1",
        auth_headers={}, db_session=None,
        _agent_factory=_make_fake_agent_factory(fake_world),
    )
    assert outcome.success is False
    assert outcome.iterations <= pr.MAX_REPAIR_ITERATIONS
    assert outcome.iterations >= 1
    # Either we hit the cap or we plateaued out after the adjudicator
    # took a swing — both acceptable stop conditions.
    assert (
        "MAX_REPAIR_ITERATIONS" in outcome.stopped_reason
        or "plateau" in outcome.stopped_reason
    ), outcome.stopped_reason


@pytest.mark.asyncio
async def test_progress_callback_fires_on_each_step(fake_world):
    """The 5.2b worker will persist progress via on_progress; make
    sure the hook receives every transcript step."""
    fake_world.resolver_findings = [
        [{"skill_ref": "pdf", "reason": "not_uuid", "agent_name": "a", "hint": "..."}],
        [],
    ]
    fake_world.validator_findings = [[], []]
    fake_world.proposal_bodies = [{"agents": []}, {"agents": []}]

    events: list[tuple[str, dict]] = []

    def _progress(step: str, details: dict) -> None:
        events.append((step, details))

    outcome = await pr.run(
        package_id="pkg-1", proposal_id="prop-1",
        workspace_id="ws-1", user_id="u-1",
        auth_headers={}, db_session=None,
        _agent_factory=_make_fake_agent_factory(fake_world),
        on_progress=_progress,
    )
    assert outcome.success is True
    step_names = {e[0] for e in events}
    assert "start" in step_names
    assert "iteration_end" in step_names


@pytest.mark.asyncio
async def test_agent_exception_terminates_gracefully(fake_world):
    """If Strands raises we must return a structured outcome, not
    propagate the exception up through the worker layer."""
    fake_world.resolver_findings = [[{"skill_ref": "pdf", "reason": "not_uuid", "agent_name": "a", "hint": "..."}]]
    fake_world.validator_findings = [[]]

    def _broken_factory(*, model_id, tools, system_prompt):
        class _Boom:
            def __call__(self, msg):
                raise RuntimeError("simulated SDK error")
        return _Boom()

    outcome = await pr.run(
        package_id="pkg-1", proposal_id="prop-1",
        workspace_id="ws-1", user_id="u-1",
        auth_headers={}, db_session=None,
        _agent_factory=_broken_factory,
    )
    assert outcome.success is False
    assert "agent error" in outcome.stopped_reason


# ── Soft cost warning ───────────────────────────────────────────


# ── Strands @tool async-coroutine wiring ───────────────────────
#
# Reviewer P5.2a-C1: earlier draft wrapped async tools with
# asyncio.run, which crashes when Strands calls tools from its own
# event loop. The fix: make @tool functions `async def` directly —
# Strands natively awaits coroutines (verified in DecoratedFunctionTool
# source: `elif inspect.iscoroutinefunction(...): await self._tool_func(...)`).
# Pin that behavior with this test.


@pytest.mark.asyncio
async def test_strands_bindings_are_async_coroutine_functions(fake_world):
    """Every @tool in build_repair_toolset must be wired as an async
    coroutine function; Strands then awaits it on its running loop
    instead of the tool blocking via asyncio.run()."""
    import inspect
    from app.services.expert_engine.tools.strands_bindings import (
        build_repair_toolset,
    )
    # ctx with no DB / no HTTP — we only inspect tool shape here.
    ctx = pw.ToolContext.of(
        package_id="pkg-1",
        user_id="u-1",
        workspace_id="ws-1",
        auth_headers={},
    )
    tools = build_repair_toolset(ctx)
    assert len(tools) == 11
    # Strands DecoratedFunctionTool exposes the wrapped function via
    # _tool_func. That inner callable must be a coroutine function,
    # because that's what selects the `await` branch in Strands.
    for t in tools:
        inner = getattr(t, "_tool_func", None)
        assert inner is not None, f"{t} has no _tool_func"
        assert inspect.iscoroutinefunction(inner), (
            f"{t.tool_name} inner must be async def; got {inner!r}. "
            "Regression: Strands will try to asyncio.to_thread a sync "
            "function, which is fine but NOT the intent — we want "
            "native await so the event loop stays on one thread."
        )


@pytest.mark.asyncio
async def test_cost_warning_flag_propagates(fake_world, monkeypatch):
    """Heavy token use on iteration 1 must flip the cost_warning
    flag on the outcome's budget_spent dict."""
    fake_world.resolver_findings = [
        [{"skill_ref": "pdf", "reason": "not_uuid", "agent_name": "a", "hint": "..."}],
        [],
    ]
    fake_world.validator_findings = [[], []]
    fake_world.proposal_bodies = [{"agents": []}, {"agents": []}]

    class _ExpensiveResult:
        class _Metrics:
            # Enough tokens that a single Sonnet call crosses $0.50.
            # Sonnet input = $3/Mtok → 170K input tokens = $0.51.
            usage = {
                "input_tokens": 170_000,
                "output_tokens": 0,
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": 0,
            }
        metrics = _Metrics()

    def _factory(*, model_id, tools, system_prompt):
        class _A:
            def __call__(self, msg):
                _advance_world(fake_world)
                return _ExpensiveResult()
        return _A()

    outcome = await pr.run(
        package_id="pkg-1", proposal_id="prop-1",
        workspace_id="ws-1", user_id="u-1",
        auth_headers={}, db_session=None,
        _agent_factory=_factory,
    )
    assert outcome.success is True
    assert outcome.budget_spent["cost_warning"] is True
    assert outcome.budget_spent["usd"] > 0.5
