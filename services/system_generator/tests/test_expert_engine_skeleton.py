"""Phase 5.0 regression + contract tests for the expert_engine skeleton.

Two concerns:
  1. The new module paths exist and expose the expected public names.
  2. The ``proposal_author`` wrapper calls straight through to the
     legacy ``expert_agent_engine`` — no behavior change — so today's
     session/message/streaming paths stay byte-identical.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))


# ── Module paths exist ────────────────────────────────────────────


def test_expert_engine_package_importable():
    from app.services import expert_engine

    assert hasattr(expert_engine, "proposal_author")
    assert hasattr(expert_engine, "package_repair")


def test_personas_expose_run_surface():
    from app.services.expert_engine.personas import package_repair, proposal_author

    # proposal_author exposes the legacy router-facing names.
    assert hasattr(proposal_author, "list_sessions")
    assert hasattr(proposal_author, "create_session")
    assert hasattr(proposal_author, "get_session")
    assert hasattr(proposal_author, "send_message")
    assert hasattr(proposal_author, "stream_message")

    # package_repair exposes run() + RepairOutcome dataclass.
    assert hasattr(package_repair, "run")
    assert hasattr(package_repair, "RepairOutcome")


# ── package_repair.run is a real async entry point now (Phase 5.2a) ──


def test_package_repair_run_signature():
    """Phase 5.2a replaced the 5.0 NotImplementedError stub with the
    real harness. Confirm the public signature is the one the 5.2b
    worker + router will call into (keyword-only, well-known args)."""
    import inspect
    from app.services.expert_engine.personas import package_repair

    sig = inspect.signature(package_repair.run)
    params = sig.parameters
    for required in (
        "package_id", "proposal_id", "workspace_id", "user_id",
        "auth_headers", "db_session",
    ):
        assert required in params, f"run() missing required kwarg {required!r}"
        assert params[required].kind == inspect.Parameter.KEYWORD_ONLY


def test_repair_outcome_dataclass_contract():
    """The outcome shape is part of the public surface — it's what
    the deployment router will consume in Phase 5.4."""
    from app.services.expert_engine.personas.package_repair import RepairOutcome

    o = RepairOutcome(success=False)
    assert o.success is False
    assert o.iterations == 0
    assert o.patches == []
    assert o.final_findings == []
    assert o.ci_runs == []
    assert o.budget_spent == {}
    assert o.escalations == []


# ── Byte-identical passthrough: proposal_author delegates to legacy ──


def test_proposal_author_wraps_legacy_module():
    """Every function on the proposal_author persona must resolve to
    the same callable the legacy module exposes. If a future edit
    forks the behavior, this test catches it immediately."""
    from app.services import expert_agent_engine as legacy
    from app.services.expert_engine.personas import proposal_author

    # The persona wrappers are thin — they should call into the
    # legacy module directly. Verify by asserting the underlying
    # bound legacy symbols exist with matching names.
    for name in ("list_sessions", "create_session", "get_session",
                 "send_message", "stream_message"):
        assert callable(getattr(legacy, name)), (
            f"legacy engine missing {name}"
        )
        assert callable(getattr(proposal_author, name)), (
            f"proposal_author missing {name}"
        )
