"""Unit tests for a2tw_runtime.gateway.tools.

The gateway client is injected via ``_mcp_client_factory`` — we never
hit a real MCP endpoint from unit tests.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SDK_ROOT = Path(__file__).resolve().parents[1]
if str(SDK_ROOT) not in sys.path:
    sys.path.insert(0, str(SDK_ROOT))

from a2tw_runtime.errors import GatewayBootstrapError  # noqa: E402
from a2tw_runtime.gateway.tools import load_gateway_tools  # noqa: E402


def _tool_name(tool):
    return getattr(tool, "tool_name", None) or getattr(tool, "_tool_name", None)


def _invoke(tool, arguments=None):
    if hasattr(tool, "invoke"):
        result = tool.invoke({"arguments": arguments or {}})
        return str(getattr(result, "content", result))
    return tool(arguments or {})


class FakeMCPClient:
    """Mimics the adapter's async surface without any I/O."""

    def __init__(
        self,
        tools: list[dict],
        *,
        fail_list: bool = False,
        call_response: dict | None = None,
        call_error: Exception | None = None,
        hang_for_s: float | None = None,
    ):
        self._tools = tools
        self._fail_list = fail_list
        self._call_response = call_response
        self._call_error = call_error
        self._hang_for_s = hang_for_s
        self.calls: list[tuple[str, dict]] = []

    async def list_tools(self):
        if self._fail_list:
            raise RuntimeError("simulated gateway outage")
        if self._hang_for_s:
            import asyncio
            await asyncio.sleep(self._hang_for_s)
        return list(self._tools)

    async def call_tool(self, name: str, arguments: dict):
        self.calls.append((name, arguments))
        if self._call_error:
            raise self._call_error
        if self._hang_for_s:
            import asyncio
            await asyncio.sleep(self._hang_for_s)
        return self._call_response or {"content": f"ok:{name}"}


def _factory(client):
    def _f(url: str, timeout_s: float):
        return client
    return _f


# ── Empty allowlist short-circuits ────────────────────────────────────


def test_empty_allowlist_returns_no_tools():
    tools = load_gateway_tools(
        allowlist=[],
        gateway_url="http://fake",
        _mcp_client_factory=_factory(FakeMCPClient([])),
    )
    assert tools == []


# ── Missing AGENTCORE_GATEWAY_URL ─────────────────────────────────────


def test_missing_gateway_url_raises(monkeypatch):
    monkeypatch.delenv("AGENTCORE_GATEWAY_URL", raising=False)
    with pytest.raises(GatewayBootstrapError, match="AGENTCORE_GATEWAY_URL"):
        load_gateway_tools(
            allowlist=["x"],
            _mcp_client_factory=_factory(FakeMCPClient([])),
        )


# ── Gateway returns targets; allowlist intersection only ─────────────


def test_allowlist_filters_to_intersection():
    gateway_targets = [
        {"name": "skill_market_intel__abc", "description": "Market intel."},
        {"name": "mcp_slack__def", "description": "Slack MCP."},
        {"name": "tool_pptx__ghi", "description": "PPTX tool."},
    ]
    allowlist = ["skill_market_intel__abc", "mcp_slack__def", "unknown_target"]

    client = FakeMCPClient(gateway_targets)
    tools = load_gateway_tools(
        allowlist=allowlist,
        gateway_url="http://fake",
        _mcp_client_factory=_factory(client),
    )
    names = sorted(_tool_name(t) for t in tools)
    assert names == ["mcp_slack__def", "skill_market_intel__abc"]


def test_unknown_allowlist_entries_logged_but_do_not_crash(caplog):
    client = FakeMCPClient([{"name": "known", "description": "x"}])
    tools = load_gateway_tools(
        allowlist=["known", "missing_one", "missing_two"],
        gateway_url="http://fake",
        _mcp_client_factory=_factory(client),
    )
    assert len(tools) == 1
    assert any("missing_one" in r.message for r in caplog.records)


# ── Gateway outage at bootstrap ──────────────────────────────────────


def test_gateway_list_failure_raises_bootstrap_error():
    client = FakeMCPClient([], fail_list=True)
    with pytest.raises(GatewayBootstrapError, match="simulated gateway outage"):
        load_gateway_tools(
            allowlist=["x"],
            gateway_url="http://fake",
            _mcp_client_factory=_factory(client),
        )


# ── Invoking a bound tool calls the right target ─────────────────────


def test_tool_invocation_forwards_to_gateway():
    client = FakeMCPClient([
        {"name": "skill_x__abc", "description": "X"},
    ])
    tools = load_gateway_tools(
        allowlist=["skill_x__abc"],
        gateway_url="http://fake",
        _mcp_client_factory=_factory(client),
    )
    result = _invoke(tools[0], {"q": "hello"})
    assert "ok:skill_x__abc" in result
    assert client.calls == [("skill_x__abc", {"q": "hello"})]


def test_tool_invocation_error_returns_error_string():
    """A single tool failure must not crash the whole agent."""
    client = FakeMCPClient(
        [{"name": "skill_x__abc", "description": "X"}],
        call_error=RuntimeError("upstream 503"),
    )
    tools = load_gateway_tools(
        allowlist=["skill_x__abc"],
        gateway_url="http://fake",
        _mcp_client_factory=_factory(client),
    )
    result = _invoke(tools[0])
    assert result.startswith("ERROR:")
    assert "skill_x__abc" in result


# ── Deterministic ordering ───────────────────────────────────────────


def test_tool_list_sorted_for_stable_model_catalog():
    client = FakeMCPClient([
        {"name": "c", "description": "c"},
        {"name": "a", "description": "a"},
        {"name": "b", "description": "b"},
    ])
    tools = load_gateway_tools(
        allowlist=["c", "a", "b"],
        gateway_url="http://fake",
        _mcp_client_factory=_factory(client),
    )
    assert [_tool_name(t) for t in tools] == ["a", "b", "c"]


# ── Review-follow-up regression guards ───────────────────────────────


def test_bootstrap_times_out_on_slow_gateway():
    """P3-2: a hung gateway must not block cold start. asyncio.wait_for
    wrapping load_tools propagates TimeoutError — the bootstrap then
    raises GatewayBootstrapError (the agent can't start at all — fine,
    the runtime supervisor will restart). Without this the agent
    process would hang indefinitely."""
    import asyncio
    client = FakeMCPClient(
        [{"name": "x", "description": "x"}],
        hang_for_s=5.0,  # > timeout_s below
    )
    with pytest.raises(GatewayBootstrapError):
        load_gateway_tools(
            allowlist=["x"],
            gateway_url="http://fake",
            timeout_s=0.05,
            _mcp_client_factory=_factory(client),
        )


def test_tool_invocation_times_out_on_slow_call():
    """P3-2: slow call_tool must surface as ERROR string, not hang."""
    client = FakeMCPClient(
        [{"name": "skill_x__abc", "description": "X"}],
        hang_for_s=5.0,
    )
    # load_tools itself must succeed — only the invocation hangs.
    # But our FakeMCPClient hangs for BOTH list_tools and call_tool
    # with the same knob. Workaround: swap after bootstrap.
    class HangOnCallOnly(FakeMCPClient):
        async def list_tools(self):
            return list(self._tools)

    client = HangOnCallOnly(
        [{"name": "skill_x__abc", "description": "X"}],
        hang_for_s=5.0,
    )
    tools = load_gateway_tools(
        allowlist=["skill_x__abc"],
        gateway_url="http://fake",
        timeout_s=0.05,
        _mcp_client_factory=_factory(client),
    )
    result = _invoke(tools[0])
    assert result.startswith("ERROR:")
    assert "timed out" in result


def test_run_sync_refuses_from_running_loop():
    """P3-1: if Strands ever invokes a tool from inside a running
    event loop, raise a clean A2TW error instead of RuntimeError."""
    import asyncio

    from a2tw_runtime.errors import GatewayInvocationError
    from a2tw_runtime.gateway.tools import _run_sync

    async def _trigger():
        async def _inner():
            return 42
        # Calling _run_sync from inside an already-running loop is
        # the pathological case. Must raise cleanly.
        return _run_sync(_inner())

    with pytest.raises(GatewayInvocationError, match="async context"):
        asyncio.run(_trigger())
