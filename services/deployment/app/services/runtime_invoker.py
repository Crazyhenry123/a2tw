"""Runtime invoker — call deployed AgentCore agents.

Provides a clean interface for invoking deployed agent systems,
managing sessions, and collecting responses.
"""

import json
import logging
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.clients.aws.agentcore_runtime import AgentCoreRuntimeClient

logger = logging.getLogger(__name__)


class RuntimeInvoker:
    """Invoke deployed agents on AgentCore Runtime."""

    def __init__(self, region: str = "us-east-1", endpoint_url: str | None = None):
        self._client = AgentCoreRuntimeClient(region=region, endpoint_url=endpoint_url)

    async def invoke(
        self,
        session: AsyncSession,
        deployment_id: str,
        user_input: str,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        """Invoke a deployed agent with user input.

        Args:
            session: DB session for looking up deployment resources.
            deployment_id: A2TW deployment ID.
            user_input: User message to send to the agent.
            session_id: Optional session ID for multi-turn conversations.

        Returns:
            {"output": str, "session_id": str, "metadata": dict}
        """
        # Look up the AgentCore runtime ARN from deployment resources
        result = await session.execute(text(
            "SELECT agentcore_resources FROM deployments.deployments WHERE id = :did"
        ), {"did": deployment_id})
        row = result.mappings().first()
        if not row:
            raise ValueError(f"Deployment {deployment_id} not found")

        resources = row["agentcore_resources"]
        if isinstance(resources, str):
            resources = json.loads(resources)

        runtime_id = resources.get("runtime_id")
        if not runtime_id:
            raise ValueError(f"Deployment {deployment_id} has no runtime_id")

        # Use the endpoint ARN from deployment, fall back to runtime ARN
        runtime_arn = resources.get("endpoint_arn") or resources.get("runtime_arn") or runtime_id

        # Create or reuse session
        invoke_session_id = session_id or f"a2tw-{deployment_id[:8]}-{uuid.uuid4().hex[:8]}"

        # Invoke the agent
        try:
            invoke_result = await self._client.invoke(
                runtime_endpoint_arn=runtime_arn,
                payload={"input": user_input, "session_id": invoke_session_id},
                session_id=invoke_session_id,
            )

            return {
                "output": invoke_result.output.get("output", str(invoke_result.output)),
                "session_id": invoke_result.session_id or invoke_session_id,
                "deployment_id": deployment_id,
                "status": invoke_result.status or "completed",
                "metadata": {
                    "runtime_id": runtime_id,
                    "agent": invoke_result.output.get("agent", ""),
                },
            }
        except Exception as e:
            logger.error("Failed to invoke deployment %s: %s", deployment_id, e)
            return {
                "output": f"Failed to invoke agent: {str(e)}",
                "session_id": invoke_session_id,
                "deployment_id": deployment_id,
                "status": "error",
                "metadata": {"error": str(e)},
            }

    async def stop(self, deployment_id: str, session_id: str) -> dict:
        """Stop a running session."""
        try:
            result = await self._client.stop_session(session_id=session_id)
            return {"stopped": True, "deployment_id": deployment_id, "session_id": session_id}
        except Exception as e:
            return {"stopped": False, "error": str(e)}
