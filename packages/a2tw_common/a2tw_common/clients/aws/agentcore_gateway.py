"""Client for Amazon Bedrock AgentCore Gateway.

Manages gateways and gateway targets (tools/MCP servers/APIs)
that agent runtimes can invoke.
Service: boto3.client('bedrock-agentcore-control')
"""

from __future__ import annotations

import logging
from typing import Any

from a2tw_common.clients.aws._base import AWSClientBase

logger = logging.getLogger(__name__)


class AgentCoreGatewayClient:
    """Manage AgentCore Gateway for tool routing and access control.

    Usage::

        client = AgentCoreGatewayClient(region="us-east-1")

        # Create a gateway
        gw_id = await client.create_gateway(name="ws-001-gateway")

        # Add a tool target
        target_id = await client.create_target(
            gateway_id=gw_id,
            name="search-tool",
            target_type="LAMBDA",
            target_config={...},
        )

        # Sync targets to update routing
        await client.sync_targets(gateway_id=gw_id)
    """

    def __init__(self, region: str = "us-east-1", endpoint_url: str | None = None) -> None:
        self._client = AWSClientBase(
            "bedrock-agentcore-control", region=region, endpoint_url=endpoint_url,
        )

    # ── Gateway CRUD ───────────────────────────────────────────────────

    async def create_gateway(self, name: str, **kwargs) -> str:
        """Create a gateway. Returns gateway ID."""
        kwargs["name"] = name
        resp = await self._client._call("create_gateway", **kwargs)
        gw_id = resp.get("gatewayId") or resp.get("gateway", {}).get("gatewayId") or resp.get("name") or resp.get("gatewayArn", "").split("/")[-1] or resp.get("id") or name
        logger.info("Created gateway: id=%s name=%s", gw_id, name)
        return gw_id

    async def get_gateway(self, gateway_id: str) -> dict:
        return await self._client._call("get_gateway", gatewayId=gateway_id)

    async def update_gateway(self, gateway_id: str, **kwargs) -> dict:
        kwargs["gatewayId"] = gateway_id
        return await self._client._call("update_gateway", **kwargs)

    async def delete_gateway(self, gateway_id: str) -> None:
        await self._client._call("delete_gateway", gatewayId=gateway_id)
        logger.info("Deleted gateway: id=%s", gateway_id)

    async def list_gateways(self, max_results: int = 50) -> list[dict]:
        resp = await self._client._call("list_gateways", maxResults=max_results)
        return resp.get("gateways", [])

    # ── Gateway Targets ────────────────────────────────────────────────

    async def create_target(self, gateway_id: str, name: str, **kwargs) -> str:
        """Add a tool/API target to a gateway. Returns target ID."""
        kwargs["gatewayId"] = gateway_id
        kwargs["name"] = name
        resp = await self._client._call("create_gateway_target", **kwargs)
        target_id = resp.get("gatewayTargetId") or resp.get("gatewayTarget", {}).get("gatewayTargetId") or resp.get("name") or resp.get("id") or name
        logger.info("Created gateway target: gw=%s target=%s name=%s", gateway_id, target_id, name)
        return target_id

    async def get_target(self, gateway_id: str, target_id: str) -> dict:
        return await self._client._call(
            "get_gateway_target",
            gatewayId=gateway_id,
            gatewayTargetId=target_id,
        )

    async def update_target(self, gateway_id: str, target_id: str, **kwargs) -> dict:
        kwargs["gatewayId"] = gateway_id
        kwargs["gatewayTargetId"] = target_id
        return await self._client._call("update_gateway_target", **kwargs)

    async def delete_target(self, gateway_id: str, target_id: str) -> None:
        await self._client._call(
            "delete_gateway_target",
            gatewayId=gateway_id,
            gatewayTargetId=target_id,
        )
        logger.info("Deleted gateway target: gw=%s target=%s", gateway_id, target_id)

    async def list_targets(self, gateway_id: str, max_results: int = 50) -> list[dict]:
        resp = await self._client._call(
            "list_gateway_targets",
            gatewayId=gateway_id,
            maxResults=max_results,
        )
        return resp.get("gatewayTargets", [])

    async def sync_targets(self, gateway_id: str) -> dict:
        """Synchronize gateway target configurations."""
        resp = await self._client._call(
            "synchronize_gateway_targets",
            gatewayId=gateway_id,
        )
        logger.info("Synchronized gateway targets: gw=%s", gateway_id)
        return resp

    def close(self) -> None:
        self._client.close()
