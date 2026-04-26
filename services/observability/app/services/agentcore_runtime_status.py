"""Bedrock AgentCore control-plane status probe.

Read-only wrapper around bedrock-agentcore-control:GetAgentRuntime
so the monitoring page can show live deployment state
(CREATING / READY / UPDATING / FAILED / DELETING / DELETED) without
relying on the deployment row snapshot.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

RETRY_CONFIG = Config(retries={"max_attempts": 2}, connect_timeout=5, read_timeout=10)


class AgentCoreRuntimeStatusClient:
    """Fetch live runtime + endpoint status from the AgentCore control plane."""

    def __init__(self, region: str = "us-east-1"):
        self._ctrl = boto3.client(
            "bedrock-agentcore-control", region_name=region, config=RETRY_CONFIG
        )
        self._region = region

    async def get_runtime_status(
        self, runtime_id: str, endpoint_id: str | None = None
    ) -> dict[str, Any]:
        """Return {status, endpoint_status, last_updated_at, failure_reason}.

        Missing runtime → status=NOT_FOUND.
        SDK/permission errors → status=UNKNOWN with a reason string.
        """
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(
            None, lambda: self._blocking_status(runtime_id, endpoint_id)
        )

    def _call_api(self, op: str, params: dict[str, Any]) -> dict[str, Any]:
        """Invoke an AgentCore control-plane operation.

        Prefers the high-level boto method when the current SDK ships it
        (bedrock-agentcore-control:get_agent_runtime landed in boto3 1.35);
        falls back to the private _make_api_call for older SDKs so this
        code keeps working in the existing ECS image.
        """
        # botocore op names: CreateAgentRuntime -> create_agent_runtime
        snake = "".join("_" + c.lower() if c.isupper() else c for c in op).lstrip("_")
        method = getattr(self._ctrl, snake, None)
        if callable(method):
            return method(**params)
        return self._ctrl._make_api_call(op, params)

    def _blocking_status(
        self, runtime_id: str, endpoint_id: str | None
    ) -> dict[str, Any]:
        try:
            resp = self._call_api("GetAgentRuntime", {"agentRuntimeId": runtime_id})
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code", "")
            if code in ("ResourceNotFoundException", "NotFoundException"):
                return {
                    "status": "NOT_FOUND",
                    "endpoint_status": None,
                    "last_updated_at": None,
                    "failure_reason": None,
                }
            # Log full boto message server-side only. The message can contain
            # our role ARN + account ID (e.g. AccessDenied exceptions), which
            # we must not echo back to users hitting /runtime-status.
            logger.warning("GetAgentRuntime failed for %s: %s", runtime_id, e)
            return {
                "status": "UNKNOWN",
                "endpoint_status": None,
                "last_updated_at": None,
                "failure_reason": "control plane unavailable",
            }
        except Exception as e:
            logger.exception("GetAgentRuntime unexpected error for %s", runtime_id)
            return {
                "status": "UNKNOWN",
                "endpoint_status": None,
                "last_updated_at": None,
                "failure_reason": "control plane unavailable",
            }

        last_updated = resp.get("lastUpdatedAt") or resp.get("updatedAt")
        if hasattr(last_updated, "isoformat"):
            last_updated = last_updated.isoformat()

        out: dict[str, Any] = {
            "status": resp.get("status", "UNKNOWN"),
            "endpoint_status": None,
            "last_updated_at": last_updated,
            "failure_reason": resp.get("failureReason"),
            "runtime_arn": resp.get("agentRuntimeArn"),
            "runtime_version": resp.get("agentRuntimeVersion"),
        }

        if endpoint_id:
            try:
                ep = self._call_api(
                    "GetAgentRuntimeEndpoint",
                    {
                        "agentRuntimeId": runtime_id,
                        "endpointName": endpoint_id,
                    },
                )
                out["endpoint_status"] = ep.get("status")
                out["endpoint_arn"] = ep.get("agentRuntimeEndpointArn")
            except ClientError as e:
                logger.debug(
                    "GetAgentRuntimeEndpoint failed for %s/%s: %s",
                    runtime_id, endpoint_id, e,
                )
            except Exception:
                logger.exception(
                    "GetAgentRuntimeEndpoint unexpected error for %s/%s",
                    runtime_id, endpoint_id,
                )

        return out
