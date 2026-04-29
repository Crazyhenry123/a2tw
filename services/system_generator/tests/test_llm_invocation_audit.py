"""Unit tests for the ``llm.invocation`` audit hook on the Expert Agent.

The hook lives in ``expert_agent_engine._emit_llm_invocation_audit`` and is
called by ``send_message`` / ``stream_message`` immediately after
``record_usage``. These tests exercise the hook helper directly so the
Strands + Bedrock + Postgres dependency graph doesn't need to be stubbed
out just to prove:

* ``action='llm.invocation'`` and ``resource_type='session'`` land on
  ``AuditLogger.log``.
* ``details`` carries ``input_tokens`` and ``output_tokens``.
* Default fire-and-forget mode swallows an ``AuditLogger.log`` exception
  so the turn completes normally.
* Mandatory mode re-raises so strict environments fail loudly.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from app.services import expert_agent_engine as engine


# ── Hook helper: happy path ─────────────────────────────────────────────

def test_emit_llm_invocation_audit_calls_auditlogger_with_expected_shape():
    """One synthetic turn -> exactly one AuditLogger.log call with the
    canonical action + resource_type + token-bearing details dict."""
    session = AsyncMock()
    user = {"id": "u-1", "email": "e@x", "role_name": "user", "department": "d"}
    details = {
        "model_id": "us.anthropic.claude-sonnet-4-6-v1",
        "input_tokens": 1234,
        "output_tokens": 567,
        "workspace_id": "w-1",
        "session_id": "s-1",
        "latency_ms": 42,
        "had_guardrail_block": False,
        "had_harness_block": False,
    }

    with patch("app.services.expert_agent_engine.AuditLogger") as mock_cls:
        mock_logger = mock_cls.return_value
        mock_logger.log = AsyncMock()

        asyncio.run(
            engine._emit_llm_invocation_audit(session, user, "s-1", details)
        )

        assert mock_logger.log.await_count == 1
        call_args = mock_logger.log.await_args
        # Positional: user, action, resource_type, resource_id
        assert call_args.args[0] == user
        assert call_args.args[1] == "llm.invocation"
        assert call_args.args[2] == "session"
        assert call_args.args[3] == "s-1"
        # Kwarg: details
        passed_details = call_args.kwargs["details"]
        assert "input_tokens" in passed_details
        assert "output_tokens" in passed_details
        assert passed_details["input_tokens"] == 1234
        assert passed_details["output_tokens"] == 567


# ── Fire-and-forget: swallow audit-write failures ───────────────────────

def test_audit_write_failure_is_swallowed_in_default_mode():
    """With ``LLM_INVOCATION_AUDIT_MANDATORY=False`` (default), a failure
    in ``AuditLogger.log`` must be logged and swallowed -- the caller
    (the turn loop) must continue uninterrupted."""
    session = AsyncMock()
    user = {"id": "u-1", "email": "", "role_name": "", "department": ""}

    with patch("app.services.expert_agent_engine.AuditLogger") as mock_cls, \
            patch.object(engine, "LLM_INVOCATION_AUDIT_MANDATORY", False):
        mock_logger = mock_cls.return_value
        mock_logger.log = AsyncMock(side_effect=RuntimeError("audit insert failed"))

        # Must NOT raise.
        asyncio.run(
            engine._emit_llm_invocation_audit(
                session, user, "s-1",
                {"input_tokens": 1, "output_tokens": 2},
            )
        )


# ── Mandatory mode: re-raise on failure ─────────────────────────────────

def test_audit_write_failure_raises_in_mandatory_mode():
    """With the mandatory flag on, an audit-write failure must propagate
    so the turn fails loudly."""
    session = AsyncMock()
    user = {"id": "u-1", "email": "", "role_name": "", "department": ""}

    with patch("app.services.expert_agent_engine.AuditLogger") as mock_cls, \
            patch.object(engine, "LLM_INVOCATION_AUDIT_MANDATORY", True):
        mock_logger = mock_cls.return_value
        mock_logger.log = AsyncMock(side_effect=RuntimeError("audit insert failed"))

        with pytest.raises(RuntimeError, match="audit insert failed"):
            asyncio.run(
                engine._emit_llm_invocation_audit(
                    session, user, "s-1",
                    {"input_tokens": 1, "output_tokens": 2},
                )
            )


# ── Default flag value ──────────────────────────────────────────────────

def test_mandatory_flag_defaults_to_false():
    """Regression guard: the env var defaults to off so existing
    deployments don't start dropping turns when this hook ships."""
    # The module-level constant is evaluated once at import time; by
    # default (no env var set), it must be False.
    assert engine.LLM_INVOCATION_AUDIT_MANDATORY is False


# ── Missing user dict still emits a row ─────────────────────────────────

def test_missing_user_dict_still_emits_audit():
    """If ``user`` is None (legacy call site not yet updated), the hook
    must still emit with a placeholder actor so the row lands."""
    session = AsyncMock()

    with patch("app.services.expert_agent_engine.AuditLogger") as mock_cls:
        mock_logger = mock_cls.return_value
        mock_logger.log = AsyncMock()

        asyncio.run(
            engine._emit_llm_invocation_audit(
                session, None, "s-1",
                {"input_tokens": 10, "output_tokens": 20},
            )
        )

        assert mock_logger.log.await_count == 1
        passed_user = mock_logger.log.await_args.args[0]
        assert isinstance(passed_user, dict)
        # Fields AuditLogger.log reads via .get() -- must at least be present
        # so .get() returns a sensible value rather than blowing up.
        assert "id" in passed_user
        assert "email" in passed_user
