"""Unit tests for a2tw_runtime.gateway.identity.

P3-3 + P3-4: the identity helper has three branches (ImportError,
context exception, success). Broken container images must fail loud
in production; local test runs must still return None.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SDK_ROOT = Path(__file__).resolve().parents[1]
if str(SDK_ROOT) not in sys.path:
    sys.path.insert(0, str(SDK_ROOT))

from a2tw_runtime.errors import IdentityError  # noqa: E402
from a2tw_runtime.gateway.identity import get_user_access_token  # noqa: E402


def test_returns_none_when_bedrock_not_installed_and_no_session(monkeypatch):
    """Local test run — no AGENTCORE_SESSION_ID, no bedrock_agentcore
    package. Must return None, not raise."""
    monkeypatch.delenv("AGENTCORE_SESSION_ID", raising=False)
    # Force the import to fail.
    monkeypatch.setitem(sys.modules, "bedrock_agentcore", None)
    monkeypatch.setitem(sys.modules, "bedrock_agentcore.runtime", None)
    monkeypatch.setitem(sys.modules, "bedrock_agentcore.runtime.context", None)
    assert get_user_access_token() is None


def test_raises_when_bedrock_missing_in_production(monkeypatch):
    """P3-4: if AGENTCORE_SESSION_ID is set we're inside a real
    AgentCore invocation. Missing bedrock_agentcore package means
    broken container — fail loud so it's caught at first call, not
    hours later when a user-scoped tool fires."""
    monkeypatch.setenv("AGENTCORE_SESSION_ID", "sess-abc")
    monkeypatch.setitem(sys.modules, "bedrock_agentcore", None)
    monkeypatch.setitem(sys.modules, "bedrock_agentcore.runtime", None)
    monkeypatch.setitem(sys.modules, "bedrock_agentcore.runtime.context", None)
    with pytest.raises(IdentityError, match="broken container image"):
        get_user_access_token()


def test_wraps_context_read_errors_as_identity_error(monkeypatch):
    """If bedrock_agentcore is present but get_workload_access_token
    raises, we wrap it as IdentityError with the exception class
    name — NOT the full message (avoid PII leak)."""
    import types

    mod_ctx = types.ModuleType("bedrock_agentcore.runtime.context")

    class _Ctx:
        @staticmethod
        def get_workload_access_token():
            raise RuntimeError("internal sdk error")

    mod_ctx.BedrockAgentCoreContext = _Ctx  # type: ignore[attr-defined]

    mod_runtime = types.ModuleType("bedrock_agentcore.runtime")
    mod_runtime.context = mod_ctx  # type: ignore[attr-defined]

    mod_root = types.ModuleType("bedrock_agentcore")
    mod_root.runtime = mod_runtime  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "bedrock_agentcore", mod_root)
    monkeypatch.setitem(sys.modules, "bedrock_agentcore.runtime", mod_runtime)
    monkeypatch.setitem(sys.modules, "bedrock_agentcore.runtime.context", mod_ctx)

    with pytest.raises(IdentityError, match="RuntimeError"):
        get_user_access_token()


def test_returns_token_on_happy_path(monkeypatch):
    import types

    mod_ctx = types.ModuleType("bedrock_agentcore.runtime.context")

    class _Ctx:
        @staticmethod
        def get_workload_access_token():
            return "workload-token-xyz"

    mod_ctx.BedrockAgentCoreContext = _Ctx  # type: ignore[attr-defined]
    mod_runtime = types.ModuleType("bedrock_agentcore.runtime")
    mod_runtime.context = mod_ctx  # type: ignore[attr-defined]
    mod_root = types.ModuleType("bedrock_agentcore")
    mod_root.runtime = mod_runtime  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "bedrock_agentcore", mod_root)
    monkeypatch.setitem(sys.modules, "bedrock_agentcore.runtime", mod_runtime)
    monkeypatch.setitem(sys.modules, "bedrock_agentcore.runtime.context", mod_ctx)

    assert get_user_access_token() == "workload-token-xyz"
