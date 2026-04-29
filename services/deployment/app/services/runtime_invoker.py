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

        # AWS invoke_agent_runtime takes ``agentRuntimeArn`` (the runtime's
        # full ARN) plus an optional ``qualifier`` for a non-default
        # endpoint. It does NOT take the endpoint ARN. Prefer runtime_arn
        # from deployment resources; fall back to runtime_id only as a
        # last resort for legacy rows.
        runtime_arn = resources.get("runtime_arn") or runtime_id

        # Create or reuse session. Multi-turn agents need the SAME
        # session id on every call; the caller passes session_id to
        # keep the thread.
        invoke_session_id = session_id or f"a2tw-{deployment_id[:8]}-{uuid.uuid4().hex[:8]}"

        # Invoke the agent
        try:
            invoke_result = await self._client.invoke(
                runtime_arn=runtime_arn,
                payload={"input": user_input},
                session_id=invoke_session_id,
            )

            # Pack shape: strands/v1 handler returns a dict with an
            # ``output`` field; some models return ``result`` or bare
            # ``text``. Fall through so we always surface something.
            raw = invoke_result.output
            if isinstance(raw, dict):
                output_text = (
                    raw.get("output")
                    or raw.get("result")
                    or raw.get("text")
                    or raw.get("response")
                    or ""
                )
                if not output_text:
                    # Agent returned a dict but without a known text
                    # field — serialize so the UI can show the shape.
                    output_text = json.dumps(raw)[:2000]
            else:
                output_text = str(raw)

            return {
                "output": output_text,
                "session_id": invoke_result.session_id or invoke_session_id,
                "deployment_id": deployment_id,
                "status": invoke_result.status or "completed",
                "metadata": {
                    "runtime_id": runtime_id,
                    "raw": raw if isinstance(raw, dict) else None,
                },
            }
        except Exception as e:
            logger.exception("Failed to invoke deployment %s", deployment_id)
            return {
                "output": f"Failed to invoke agent: {str(e)}",
                "session_id": invoke_session_id,
                "deployment_id": deployment_id,
                "status": "error",
                "metadata": {"error": str(e)},
            }

    async def invoke_stream(
        self,
        session: AsyncSession,
        deployment_id: str,
        user_input: str,
        session_id: str | None = None,
    ):
        """Yield raw SSE bytes from AgentCore for the given deployment.

        Resolves the runtime ARN the same way ``invoke`` does, then
        delegates to the client's streaming API. The caller is a FastAPI
        StreamingResponse that forwards each chunk to the browser.
        """
        result = await session.execute(
            text("SELECT agentcore_resources FROM deployments.deployments WHERE id = :did"),
            {"did": deployment_id},
        )
        row = result.mappings().first()
        if not row:
            raise ValueError(f"Deployment {deployment_id} not found")
        resources = row["agentcore_resources"]
        if isinstance(resources, str):
            resources = json.loads(resources)
        runtime_arn = (
            resources.get("runtime_arn")
            or resources.get("endpoint_arn")
            or resources.get("runtime_id")
        )
        if not runtime_arn:
            raise ValueError(f"Deployment {deployment_id} has no runtime_arn")

        invoke_session_id = session_id or f"a2tw-{deployment_id[:8]}-{uuid.uuid4().hex[:8]}"
        async for chunk in self._client.invoke_stream(
            runtime_arn=runtime_arn,
            payload={"input": user_input},
            session_id=invoke_session_id,
        ):
            yield chunk

    async def stop(self, deployment_id: str, session_id: str) -> dict:
        """Stop a running session."""
        try:
            result = await self._client.stop_session(session_id=session_id)
            return {"stopped": True, "deployment_id": deployment_id, "session_id": session_id}
        except Exception as e:
            return {"stopped": False, "error": str(e)}
