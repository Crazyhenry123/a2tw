"""Client for Amazon Bedrock AgentCore Runtime (data plane).

Handles: invoke_agent_runtime, session management, stop.
Service: boto3.client('bedrock-agentcore')
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from a2tw_common.clients.aws._base import AWSClientBase

logger = logging.getLogger(__name__)


# AgentCore validates ``runtimeSessionId`` length: must be 33..100 chars.
# Callers pass short ids like ``a2tw-<pkg>-<nonce>`` (~16 chars); we
# pad deterministically so the same caller-id always maps to the same
# runtime session id (multi-turn continuity depends on this).
_SESSION_ID_MIN = 33
_SESSION_ID_MAX = 100


def _normalize_session_id(raw: str) -> str:
    """Coerce ``raw`` to the 33..100 char range the API requires.

    * Already-compliant ids pass through unchanged.
    * Over-long ids are truncated to the max.
    * Short ids are padded with a filler derived from themselves so
      two invocations with the same raw id hit the same runtime session
      on the server.
    """
    if _SESSION_ID_MIN <= len(raw) <= _SESSION_ID_MAX:
        return raw
    if len(raw) > _SESSION_ID_MAX:
        return raw[:_SESSION_ID_MAX]
    filler = (raw * _SESSION_ID_MIN)[: _SESSION_ID_MIN - len(raw)]
    return f"{raw}-{filler}"[:_SESSION_ID_MAX]


@dataclass
class RuntimeInvocationResult:
    """Result from invoking an agent runtime."""

    output: dict[str, Any] = field(default_factory=dict)
    session_id: str | None = None
    status: str | None = None


class AgentCoreRuntimeClient:
    """Invoke and manage agent runtimes on AgentCore.

    Usage::

        client = AgentCoreRuntimeClient(region="us-east-1")

        # Invoke an agent runtime
        result = await client.invoke(
            runtime_endpoint_arn="arn:aws:bedrock-agentcore:...",
            payload={"input": "Analyze sales data"},
            session_id="session-123",
        )

        # Stop a session
        await client.stop_session(session_id="session-123")
    """

    def __init__(self, region: str = "us-east-1", endpoint_url: str | None = None) -> None:
        self._client = AWSClientBase("bedrock-agentcore", region=region, endpoint_url=endpoint_url)
        self._control = AWSClientBase("bedrock-agentcore-control", region=region, endpoint_url=endpoint_url)

    async def invoke(
        self,
        runtime_arn: str,
        payload: dict[str, Any],
        session_id: str | None = None,
        qualifier: str | None = None,
        content_type: str = "application/json",
        accept: str = "application/json",
    ) -> RuntimeInvocationResult:
        """Invoke an agent runtime.

        The AWS boto3 signature for ``invoke_agent_runtime`` takes:
        ``agentRuntimeArn`` (NOT ``agentRuntimeEndpointArn``),
        ``runtimeSessionId`` (NOT ``sessionId``), and
        ``payload`` as ``bytes`` (NOT a dict — we JSON-encode here so
        callers can pass the natural Python shape).

        ``qualifier`` selects a non-default endpoint ("live", etc.);
        omit to hit the default endpoint.

        Response body is a StreamingBody on ``response["response"]``;
        we read + JSON-decode it (falling back to raw text on decode
        failure so callers can still show the model's reply).
        """
        import json as _json

        # runtimeSessionId has a strict length contract (33..100 chars).
        # Callers pass short ids like "a2tw-xxxx-yyyy" (~16 chars),
        # which the real API rejects with ValidationException. Pad
        # with a deterministic suffix so the same input maps to the
        # same runtime session (important for multi-turn).
        sid = _normalize_session_id(session_id) if session_id else None

        kwargs: dict[str, Any] = {
            "agentRuntimeArn": runtime_arn,
            "payload": _json.dumps(payload).encode("utf-8"),
            "contentType": content_type,
            "accept": accept,
        }
        if sid:
            kwargs["runtimeSessionId"] = sid
        if qualifier:
            kwargs["qualifier"] = qualifier

        resp = await self._client._call("invoke_agent_runtime", **kwargs)

        # Body is a StreamingBody keyed under ``response``.
        body_stream = resp.get("response")
        body_text = ""
        try:
            if body_stream is not None and hasattr(body_stream, "read"):
                raw = body_stream.read()
                body_text = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else str(raw)
            elif isinstance(body_stream, (bytes, bytearray)):
                body_text = body_stream.decode("utf-8")
            elif isinstance(body_stream, str):
                body_text = body_stream
        except Exception:  # pragma: no cover - paranoid
            body_text = ""

        # Try to parse as JSON; if not, keep the raw text so the UI
        # can still display whatever the agent returned.
        output: Any
        if body_text:
            try:
                output = _json.loads(body_text)
            except (ValueError, TypeError):
                output = {"output": body_text}
        else:
            output = {}

        return RuntimeInvocationResult(
            output=output,
            # The runtimeSessionId is what the caller needs to echo back
            # for multi-turn; boto3 returns it under ``runtimeSessionId``.
            session_id=resp.get("runtimeSessionId") or sid,
            status=resp.get("statusCode") or resp.get("status"),
        )

    async def invoke_stream(
        self,
        runtime_arn: str,
        payload: dict[str, Any],
        session_id: str | None = None,
        qualifier: str | None = None,
        content_type: str = "application/json",
        accept: str = "text/event-stream",
    ):
        """Invoke and yield raw SSE chunks as they arrive.

        AgentCore returns the response body as a StreamingBody under
        ``response`` (botocore shape: type=blob, streaming=True). When
        the agent entry_point is an async generator and accept is
        text/event-stream, AgentCore frames each yielded dict as one SSE
        ``data:`` line. We read the body chunk-by-chunk and yield
        whatever bytes arrive, leaving SSE parsing to the caller.
        """
        import asyncio as _asyncio
        import json as _json

        kwargs: dict[str, Any] = {
            "agentRuntimeArn": runtime_arn,
            "payload": _json.dumps(payload).encode("utf-8"),
            "contentType": content_type,
            "accept": accept,
        }
        if session_id:
            kwargs["runtimeSessionId"] = session_id
        if qualifier:
            kwargs["qualifier"] = qualifier

        resp = await self._client._call("invoke_agent_runtime", **kwargs)
        body_stream = resp.get("response")
        if body_stream is None:
            return

        loop = _asyncio.get_running_loop()

        # Prefer StreamingBody.iter_chunks() (confirmed by botocore model:
        # response is a blob with streaming=True). Fall back to event-stream
        # iteration defensively in case a future SDK version flips the shape.
        if hasattr(body_stream, "iter_chunks"):
            chunks_iter = None

            def _next_chunk():
                nonlocal chunks_iter
                if chunks_iter is None:
                    chunks_iter = body_stream.iter_chunks(chunk_size=4096)
                try:
                    return next(chunks_iter)
                except StopIteration:
                    return None

            while True:
                chunk = await loop.run_in_executor(None, _next_chunk)
                if not chunk:
                    return
                yield chunk if isinstance(chunk, (bytes, bytearray)) else str(chunk).encode("utf-8")
        else:
            # EventStream path: iterate events, extract payload bytes.
            events_iter = iter(body_stream)

            def _next_event():
                try:
                    return next(events_iter)
                except StopIteration:
                    return None

            while True:
                event = await loop.run_in_executor(None, _next_event)
                if event is None:
                    return
                data = None
                if isinstance(event, dict):
                    data = event.get("payload") or event.get("bytes_") or event.get("bytes")
                    if data is None:
                        for v in event.values():
                            if isinstance(v, dict):
                                data = v.get("bytes") or v.get("payload")
                                if data:
                                    break
                if not data:
                    continue
                yield bytes(data)

    async def invoke_command(
        self,
        runtime_endpoint_arn: str,
        command: str,
        session_id: str | None = None,
    ) -> dict:
        """Execute a deterministic shell command on an agent runtime."""
        kwargs: dict[str, Any] = {
            "agentRuntimeEndpointArn": runtime_endpoint_arn,
            "command": command,
        }
        if session_id:
            kwargs["sessionId"] = session_id

        return await self._client._call("invoke_agent_runtime_command", **kwargs)

    async def stop_session(self, session_id: str) -> dict:
        """Stop a running runtime session."""
        return await self._client._call("stop_runtime_session", sessionId=session_id)

    async def list_sessions(self, max_results: int = 50) -> list[dict]:
        """List active sessions."""
        resp = await self._client._call("list_sessions", maxResults=max_results)
        return resp.get("sessions", [])

    # ── Control Plane (create/manage runtimes) ──────────────────────────

    async def create_runtime(self, **kwargs) -> dict:
        """Create an agent runtime (control plane)."""
        return await self._control._call("create_agent_runtime", **kwargs)

    async def create_runtime_endpoint(self, agent_runtime_id: str, name: str, **kwargs) -> dict:
        """Create a runtime endpoint (control plane)."""
        kwargs["agentRuntimeId"] = agent_runtime_id
        kwargs["name"] = name
        return await self._control._call("create_agent_runtime_endpoint", **kwargs)

    async def get_runtime(self, agent_runtime_id: str) -> dict:
        """Get runtime status (control plane)."""
        return await self._control._call("get_agent_runtime", agentRuntimeId=agent_runtime_id)

    async def get_runtime_endpoint(self, agent_runtime_endpoint_id: str) -> dict:
        """Get runtime endpoint status (control plane)."""
        return await self._control._call("get_agent_runtime_endpoint", agentRuntimeEndpointId=agent_runtime_endpoint_id)

    def close(self) -> None:
        self._client.close()
        self._control.close()
