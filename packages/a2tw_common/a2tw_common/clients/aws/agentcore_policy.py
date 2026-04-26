"""Client for Amazon Bedrock AgentCore Policy service.

Control plane: create/manage Cedar policies and policy engines.
Policy generation: natural language → Cedar compilation.
Service: boto3.client('bedrock-agentcore-control')
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from a2tw_common.clients.aws._base import AWSClientBase

logger = logging.getLogger(__name__)


@dataclass
class PolicyGenerationResult:
    """Result of natural-language → Cedar policy generation."""

    generation_id: str
    status: str
    cedar_policies: list[str] | None = None


class AgentCorePolicyClient:
    """Manage Cedar policies and policy engines for tool-call governance.

    Usage::

        client = AgentCorePolicyClient(region="us-east-1")

        # Create a policy engine (one per workspace/environment)
        engine_id = await client.create_policy_engine(name="ws-001-engine")

        # Generate Cedar from natural language
        gen = await client.generate_policy(
            engine_id=engine_id,
            description="Allow only read-only tools for content_writer agents",
        )

        # Create a Cedar policy directly
        policy_id = await client.create_policy(
            engine_id=engine_id,
            cedar_text='permit(principal, action == Action::"invoke_tool", resource) '
                       'when { resource.toolName in ["search", "calculator"] };',
        )
    """

    def __init__(self, region: str = "us-east-1", endpoint_url: str | None = None) -> None:
        self._client = AWSClientBase(
            "bedrock-agentcore-control", region=region, endpoint_url=endpoint_url,
        )

    # ── Policy Engines ─────────────────────────────────────────────────

    async def create_policy_engine(self, name: str, description: str = "") -> str:
        """Create a policy engine. Returns engine ID."""
        kwargs: dict[str, Any] = {"name": name}
        if description:
            kwargs["description"] = description
        resp = await self._client._call("create_policy_engine", **kwargs)
        engine_id = resp.get("policyEngineId") or resp.get("policyEngine", {}).get("policyEngineId") or resp.get("name") or resp.get("id") or name
        logger.info("Created policy engine: id=%s name=%s", engine_id, name)
        return engine_id

    async def get_policy_engine(self, engine_id: str) -> dict:
        return await self._client._call("get_policy_engine", policyEngineId=engine_id)

    async def list_policy_engines(self, max_results: int = 50) -> list[dict]:
        resp = await self._client._call("list_policy_engines", maxResults=max_results)
        return resp.get("policyEngines", [])

    async def delete_policy_engine(self, engine_id: str) -> None:
        await self._client._call("delete_policy_engine", policyEngineId=engine_id)
        logger.info("Deleted policy engine: id=%s", engine_id)

    # ── Cedar Policies ─────────────────────────────────────────────────

    async def create_policy(
        self,
        name: str,
        policy_type: str = "CEDAR",
        policy_document: str = "",
        description: str = "",
    ) -> str:
        """Create a Cedar policy. Returns policy ID."""
        kwargs: dict[str, Any] = {
            "name": name,
            "policyType": policy_type,
        }
        if policy_document:
            kwargs["policyDocument"] = policy_document
        if description:
            kwargs["description"] = description
        resp = await self._client._call("create_policy", **kwargs)
        policy_id = resp.get("policyId") or resp.get("policy", {}).get("policyId") or resp.get("name") or resp.get("id") or name
        logger.info("Created policy: id=%s name=%s", policy_id, name)
        return policy_id

    async def get_policy(self, policy_id: str) -> dict:
        return await self._client._call("get_policy", policyId=policy_id)

    async def update_policy(self, policy_id: str, **kwargs) -> dict:
        kwargs["policyId"] = policy_id
        return await self._client._call("update_policy", **kwargs)

    async def delete_policy(self, policy_id: str) -> None:
        await self._client._call("delete_policy", policyId=policy_id)
        logger.info("Deleted policy: id=%s", policy_id)

    async def list_policies(self, max_results: int = 50) -> list[dict]:
        resp = await self._client._call("list_policies", maxResults=max_results)
        return resp.get("policies", [])

    # ── Policy Generation (natural language → Cedar) ───────────────────

    async def generate_policy(
        self,
        description: str,
    ) -> PolicyGenerationResult:
        """Start policy generation from natural language description."""
        resp = await self._client._call(
            "start_policy_generation",
            description=description,
        )
        gen_id = resp["policyGenerationId"]
        logger.info("Started policy generation: id=%s", gen_id)
        return PolicyGenerationResult(
            generation_id=gen_id,
            status=resp.get("status", "IN_PROGRESS"),
        )

    async def get_policy_generation(self, generation_id: str) -> dict:
        return await self._client._call(
            "get_policy_generation", policyGenerationId=generation_id,
        )

    async def list_policy_generation_assets(self, generation_id: str) -> list[dict]:
        """Get the generated Cedar policy text after generation completes."""
        resp = await self._client._call(
            "list_policy_generation_assets", policyGenerationId=generation_id,
        )
        return resp.get("assets", [])

    def close(self) -> None:
        self._client.close()
