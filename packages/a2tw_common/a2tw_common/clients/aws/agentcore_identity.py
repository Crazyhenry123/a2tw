"""Client for Amazon Bedrock AgentCore Identity.

Control plane: create/manage workload identities.
Data plane:    obtain access tokens for agent workloads.
"""

from __future__ import annotations

import logging
from typing import Any

from a2tw_common.clients.aws._base import AWSClientBase

logger = logging.getLogger(__name__)


class AgentCoreIdentityClient:
    """Manage agent workload identities and access tokens.

    Usage::

        client = AgentCoreIdentityClient(region="us-east-1")

        # Create a workload identity for an agent
        identity_id = await client.create_workload_identity(
            name="agent-data-analyst-001",
        )

        # Get an access token for the agent
        token = await client.get_access_token(workload_identity_id=identity_id)
    """

    def __init__(self, region: str = "us-east-1", endpoint_url: str | None = None) -> None:
        self._control = AWSClientBase(
            "bedrock-agentcore-control", region=region, endpoint_url=endpoint_url,
        )
        self._data = AWSClientBase(
            "bedrock-agentcore", region=region, endpoint_url=endpoint_url,
        )

    # ── Workload Identity Management ───────────────────────────────────

    async def create_workload_identity(self, name: str, **kwargs) -> str:
        """Create a workload identity. Returns identity ID or name."""
        kwargs["name"] = name
        resp = await self._control._call("create_workload_identity", **kwargs)
        # Response may contain workloadIdentityId, workloadIdentityArn, or just name
        wid = (
            resp.get("workloadIdentityId")
            or resp.get("workloadIdentity", {}).get("workloadIdentityId")
            or resp.get("name")
            or resp.get("workloadIdentityArn", "").split("/")[-1]
            or resp.get("id")
            or name
        )
        logger.info("Created workload identity: id=%s name=%s", wid, name)
        return wid

    async def get_workload_identity(self, identity_id: str) -> dict:
        return await self._control._call(
            "get_workload_identity", workloadIdentityId=identity_id,
        )

    async def update_workload_identity(self, identity_id: str, **kwargs) -> dict:
        kwargs["workloadIdentityId"] = identity_id
        return await self._control._call("update_workload_identity", **kwargs)

    async def delete_workload_identity(self, identity_id: str) -> None:
        await self._control._call(
            "delete_workload_identity", workloadIdentityId=identity_id,
        )
        logger.info("Deleted workload identity: id=%s", identity_id)

    async def list_workload_identities(self, max_results: int = 50) -> list[dict]:
        resp = await self._control._call(
            "list_workload_identities", maxResults=max_results,
        )
        return resp.get("workloadIdentities", [])

    # ── Access Tokens (data plane) ─────────────────────────────────────

    async def get_access_token(self, workload_identity_id: str) -> dict:
        """Get an access token for a workload identity."""
        return await self._data._call(
            "get_workload_access_token",
            workloadIdentityId=workload_identity_id,
        )

    async def get_access_token_for_jwt(
        self, workload_identity_id: str, jwt_token: str,
    ) -> dict:
        """Exchange a JWT for a workload access token."""
        return await self._data._call(
            "get_workload_access_token_for_jwt",
            workloadIdentityId=workload_identity_id,
            jwtToken=jwt_token,
        )

    async def get_access_token_for_user(
        self, workload_identity_id: str, user_id: str,
    ) -> dict:
        """Get access token scoped to a specific user."""
        return await self._data._call(
            "get_workload_access_token_for_user_id",
            workloadIdentityId=workload_identity_id,
            userId=user_id,
        )

    # ── Resource Credentials ───────────────────────────────────────────

    async def get_resource_api_key(self, **kwargs) -> dict:
        """Get an API key for a resource."""
        return await self._data._call("get_resource_api_key", **kwargs)

    async def get_resource_oauth2_token(self, **kwargs) -> dict:
        """Get an OAuth2 token for a resource."""
        return await self._data._call("get_resource_oauth2_token", **kwargs)

    def close(self) -> None:
        self._control.close()
        self._data.close()
