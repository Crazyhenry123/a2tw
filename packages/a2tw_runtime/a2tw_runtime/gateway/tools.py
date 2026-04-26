"""Bootstrap gateway-backed tools at agent cold start.

The generated entry_point calls ``load_gateway_tools(allowlist=...)``
once before building the Strands ``Agent``. We:

1. Read ``AGENTCORE_RUNTIME_URL`` + ``AGENTCORE_GATEWAY_URL`` from env.
   Both are set by the AgentCore runtime when it launches the package.
2. Call MCP ``tools/list`` against the gateway.
3. Filter results by the agent's allowlist (pinned at build time —
   matches the deterministic ``_unique_target_name`` keys from the
   dept-gateway manager).
4. Wrap each matched target as a Strands ``@tool`` callable whose
   body invokes the gateway via MCP ``tools/call``.

Design choices
--------------

* **Allowlist is mandatory.** An empty list returns ``[]`` — we never
  "inherit all dept tools" silently; the build-time pin is the
  authorization surface. Phase 1 invariant: the package builder
  computed the allowlist from *authorized* skills only.

* **Sync client, not async.** Strands tools today are sync functions;
  we don't want every gateway call to force the agent into an event
  loop it didn't opt into. The MCP client is wrapped with
  ``asyncio.run`` per call — acceptable for LLM-latency workloads
  (~100ms gateway round-trip vs ~1s model inference).

* **Errors surface as strings.** A gateway timeout returns an error
  string to the model (``"ERROR: gateway tool X timed out"``) rather
  than raising — the model can recover by trying another tool or
  admitting failure to the user. An unhandled exception would crash
  the whole response.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any, Callable

from a2tw_runtime.errors import GatewayBootstrapError, GatewayInvocationError

logger = logging.getLogger(__name__)


def load_gateway_tools(
    allowlist: list[str],
    *,
    gateway_url: str | None = None,
    timeout_s: float = 10.0,
    _mcp_client_factory: Callable[..., Any] | None = None,
) -> list[Callable[..., Any]]:
    """Return gateway-backed Strands tools matching ``allowlist``.

    Parameters
    ----------
    allowlist
        Deterministic gateway-target names pinned at package build
        time (e.g. ``["skill_market_intel__00000000", "mcp_slack__..."]``).
        Order doesn't matter; the returned list is sorted by name so
        the model's tool catalog is deterministic across runs.
    gateway_url
        Override for ``AGENTCORE_GATEWAY_URL``. Tests inject here.
    timeout_s
        Per-call MCP timeout.
    _mcp_client_factory
        Test-only seam. Production pulls from ``mcp`` package.
    """
    if not allowlist:
        logger.info("Empty gateway allowlist — no gateway tools to load")
        return []

    url = gateway_url or os.environ.get("AGENTCORE_GATEWAY_URL")
    if not url:
        raise GatewayBootstrapError(
            "AGENTCORE_GATEWAY_URL is not set. The AgentCore runtime "
            "should inject this — check the runtime.json deployment "
            "config in the generated package."
        )

    client_factory = _mcp_client_factory or _default_mcp_client_factory
    try:
        client = client_factory(url=url, timeout_s=timeout_s)
        remote_tools = _run_sync(
            asyncio.wait_for(client.list_tools(), timeout=timeout_s)
        )
    except Exception as e:
        raise GatewayBootstrapError(
            f"Failed to list gateway tools at {url}: {e}"
        ) from e

    remote_by_name = {t["name"]: t for t in remote_tools}
    allowed = sorted(set(allowlist) & set(remote_by_name))
    missing = sorted(set(allowlist) - set(remote_by_name))

    if missing:
        # Missing targets are a real concern — the dept admin may have
        # delisted a skill post-deploy. Surface loudly but don't crash
        # the agent; the remaining tools still work.
        logger.warning(
            "Gateway allowlist references %d targets not exposed: %s",
            len(missing), missing,
        )

    tool_decorator = _resolve_tool_decorator()
    tools: list[Callable[..., Any]] = []
    for name in allowed:
        spec = remote_by_name[name]
        tools.append(_build_gateway_tool(client, spec, timeout_s, tool_decorator))
    logger.info(
        "Loaded %d gateway tools (allowlisted=%d, available=%d)",
        len(tools), len(allowlist), len(remote_tools),
    )
    return tools


def _build_gateway_tool(
    client: Any,
    spec: dict,
    timeout_s: float,
    tool_decorator: Callable[..., Any],
) -> Callable[..., Any]:
    """Wrap one gateway target as a Strands tool callable."""
    name = spec["name"]
    description = spec.get("description", "") or f"Gateway tool {name}"

    def _invoke(arguments: dict | None = None) -> str:
        try:
            # P3-2: wrap the async call in asyncio.wait_for so a hung
            # gateway doesn't freeze the agent indefinitely. The
            # except asyncio.TimeoutError below was previously dead
            # code because nothing raised it.
            result = _run_sync(
                asyncio.wait_for(
                    client.call_tool(name=name, arguments=arguments or {}),
                    timeout=timeout_s,
                ),
            )
            # MCP call_tool returns a structured result; we return its
            # rendered content to the model.
            if isinstance(result, dict) and "content" in result:
                return str(result["content"])
            return str(result)
        except asyncio.TimeoutError:
            logger.warning("Gateway tool %s timed out after %ss", name, timeout_s)
            return f"ERROR: gateway tool {name!r} timed out"
        except Exception as e:
            logger.exception("Gateway tool %s failed", name)
            return f"ERROR: gateway tool {name!r} failed: {e.__class__.__name__}"

    _invoke.__name__ = _safe_callable_name(name)
    _invoke.__doc__ = description
    return tool_decorator(name=name, description=description)(_invoke)


def _safe_callable_name(gateway_name: str) -> str:
    """Gateway names can contain ``__`` / dashes etc. which are fine
    for tool catalogs but not Python identifiers. Make a safe ``__name__``."""
    out = "".join(c if c.isalnum() or c == "_" else "_" for c in gateway_name)
    if not out or not (out[0].isalpha() or out[0] == "_"):
        out = "_" + out
    return out


def _run_sync(coro):
    """Run an async coroutine from sync Strands context.

    Strands tools are sync callables, so we open a fresh event loop
    per call. P3-1: if Strands ever calls a tool from an async
    context (e.g. a future streaming path), ``asyncio.run`` would
    raise a bare ``RuntimeError("cannot be called from a running
    event loop")``. Detect that case and raise a clean, actionable
    A2TW error instead — much easier to debug in production.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass  # no running loop — the normal path
    else:
        # Caller is in an async context. Close the coroutine so we
        # don't leak a "never awaited" warning, then fail loudly.
        coro.close()
        raise GatewayInvocationError(
            "a2tw_runtime.gateway invoked from an async context. "
            "Strands tools must be sync; use an async-aware SDK "
            "variant if you need await support."
        )
    return asyncio.run(coro)


def _resolve_tool_decorator() -> Callable[..., Any]:
    """Return ``strands.tool`` or a passthrough for tests."""
    try:
        from strands import tool  # type: ignore[import-not-found]
        return tool
    except ImportError:

        def _passthrough(name: str, description: str):
            def _wrap(fn):
                fn._tool_name = name  # type: ignore[attr-defined]
                fn._tool_description = description  # type: ignore[attr-defined]
                return fn
            return _wrap

        return _passthrough


def _default_mcp_client_factory(url: str, timeout_s: float) -> Any:
    """Production MCP client. Lazy-imported so tests can bypass it."""
    # Local import — keeps the module importable when the `mcp`
    # package isn't installed (e.g. running unit tests in a lightweight
    # environment).
    try:
        from mcp import ClientSession  # type: ignore[import-not-found]
        from mcp.client.sse import sse_client  # type: ignore[import-not-found]
    except ImportError as e:
        raise GatewayBootstrapError(
            "mcp package not installed. The generated pyproject.toml "
            "should pin `a2tw-runtime` which depends on `mcp>=1.0`."
        ) from e

    return _MCPClientAdapter(url=url, timeout_s=timeout_s)


class _MCPClientAdapter:
    """Thin adapter exposing ``list_tools()`` + ``call_tool(name, arguments)``
    over an MCP SSE connection.

    We open a fresh connection per operation. AgentCore runtimes are
    short-lived (cold start → handle → terminate), so pooling adds
    more complexity than throughput.
    """

    def __init__(self, url: str, timeout_s: float):
        self.url = url
        self.timeout_s = timeout_s

    async def list_tools(self) -> list[dict]:
        from mcp import ClientSession  # type: ignore[import-not-found]
        from mcp.client.sse import sse_client  # type: ignore[import-not-found]

        async with sse_client(self.url) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                resp = await session.list_tools()
                return [
                    {"name": t.name, "description": t.description or ""}
                    for t in resp.tools
                ]

    async def call_tool(self, name: str, arguments: dict) -> Any:
        from mcp import ClientSession  # type: ignore[import-not-found]
        from mcp.client.sse import sse_client  # type: ignore[import-not-found]

        async with sse_client(self.url) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await session.call_tool(name, arguments)
