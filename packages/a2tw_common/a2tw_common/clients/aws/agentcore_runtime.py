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
        runtime_endpoint_arn: str,
        payload: dict[str, Any],
        session_id: str | None = None,
        qualifier: str | None = None,
    ) -> RuntimeInvocationResult:
        """Invoke an agent runtime endpoint."""
        kwargs: dict[str, Any] = {
            "agentRuntimeEndpointArn": runtime_endpoint_arn,
            "payload": payload,
        }
        if session_id:
            kwargs["sessionId"] = session_id
        if qualifier:
            kwargs["qualifier"] = qualifier

        resp = await self._client._call("invoke_agent_runtime", **kwargs)
        return RuntimeInvocationResult(
            output=resp.get("output", {}),
            session_id=resp.get("sessionId"),
            status=resp.get("status"),
        )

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
