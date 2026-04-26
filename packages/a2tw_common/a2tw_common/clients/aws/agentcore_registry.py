"""Client for Amazon Bedrock AgentCore Registry.

Governed catalog for agents, tools, skills, and MCP servers
with publish/review/approve workflow.
Service: boto3.client('bedrock-agentcore-control')
"""

from __future__ import annotations

import logging
from typing import Any

from a2tw_common.clients.aws._base import AWSClientBase

logger = logging.getLogger(__name__)


class AgentCoreRegistryClient:
    """Manage the AgentCore Registry for governed agent/tool catalogs.

    Usage::

        client = AgentCoreRegistryClient(region="us-east-1")

        # Create a registry
        reg_id = await client.create_registry(name="a2tw-production")

        # Publish an agent record
        record_id = await client.create_record(
            registry_id=reg_id,
            record_type="AGENT",
            name="data-analyst-agent",
            metadata={"model": "claude-sonnet-4-6", "skills": [...]},
        )

        # Submit for approval
        await client.submit_for_approval(registry_id=reg_id, record_id=record_id)
    """

    def __init__(self, region: str = "us-east-1", endpoint_url: str | None = None) -> None:
        self._control = AWSClientBase(
            "bedrock-agentcore-control", region=region, endpoint_url=endpoint_url,
        )
        self._data = AWSClientBase(
            "bedrock-agentcore", region=region, endpoint_url=endpoint_url,
        )

    # ── Registry Management ────────────────────────────────────────────

    async def create_registry(self, name: str, **kwargs) -> str:
        """Create a registry. Returns registry ID (the 12-16 char tail of the ARN).

        AWS returns ``registryArn`` like
        ``arn:aws:bedrock-agentcore:us-east-1:<acct>:registry/<id>``. Downstream
        API calls (``create_registry_record``) want the registryId portion,
        NOT the caller-supplied ``name`` (which can exceed the 16-char limit).
        """
        kwargs["name"] = name
        resp = await self._control._call("create_registry", **kwargs)
        # Prefer the bare id/ARN fields from the response; fall back to
        # parsing the tail off registryArn.
        reg_id = (
            resp.get("registryId")
            or resp.get("registry", {}).get("registryId")
        )
        if not reg_id:
            arn = (
                resp.get("registryArn")
                or resp.get("registry", {}).get("registryArn")
                or ""
            )
            if arn:
                reg_id = arn.rsplit("/", 1)[-1]
        if not reg_id:
            reg_id = resp.get("id") or name
        logger.info("Created registry: id=%s name=%s", reg_id, name)
        return reg_id

    async def get_registry(self, registry_id: str) -> dict:
        return await self._control._call("get_registry", registryId=registry_id)

    async def update_registry(self, registry_id: str, **kwargs) -> dict:
        kwargs["registryId"] = registry_id
        return await self._control._call("update_registry", **kwargs)

    async def delete_registry(self, registry_id: str) -> None:
        await self._control._call("delete_registry", registryId=registry_id)
        logger.info("Deleted registry: id=%s", registry_id)

    async def list_registries(self, max_results: int = 50) -> list[dict]:
        resp = await self._control._call("list_registries", maxResults=max_results)
        return resp.get("registries", [])

    # ── Registry Records ───────────────────────────────────────────────

    async def create_record(self, registry_id: str, **kwargs) -> str:
        """Create a registry record (agent, tool, skill, etc.). Returns record ID."""
        kwargs["registryId"] = registry_id
        resp = await self._control._call("create_registry_record", **kwargs)
        record_id = resp.get("registryRecordId") or resp.get("registryRecord", {}).get("registryRecordId") or resp.get("name") or resp.get("id") or kwargs.get("name", "")
        logger.info("Created registry record: registry=%s record=%s", registry_id, record_id)
        return record_id

    async def get_record(self, registry_id: str, record_id: str) -> dict:
        return await self._control._call(
            "get_registry_record",
            registryId=registry_id,
            registryRecordId=record_id,
        )

    async def update_record(self, registry_id: str, record_id: str, **kwargs) -> dict:
        kwargs["registryId"] = registry_id
        kwargs["registryRecordId"] = record_id
        return await self._control._call("update_registry_record", **kwargs)

    async def update_record_status(
        self, registry_id: str, record_id: str, status: str,
    ) -> dict:
        return await self._control._call(
            "update_registry_record_status",
            registryId=registry_id,
            registryRecordId=record_id,
            status=status,
        )

    async def delete_record(self, registry_id: str, record_id: str) -> None:
        await self._control._call(
            "delete_registry_record",
            registryId=registry_id,
            registryRecordId=record_id,
        )

    async def submit_for_approval(self, registry_id: str, record_id: str) -> dict:
        """Submit a record for review/approval."""
        return await self._control._call(
            "submit_registry_record_for_approval",
            registryId=registry_id,
            registryRecordId=record_id,
        )

    async def list_records(self, registry_id: str, max_results: int = 50) -> list[dict]:
        resp = await self._control._call(
            "list_registry_records",
            registryId=registry_id,
            maxResults=max_results,
        )
        return resp.get("registryRecords", [])

    # ── Search (data plane) ────────────────────────────────────────────

    async def search(self, query: str, max_results: int = 20) -> list[dict]:
        """Search registry records across all registries."""
        resp = await self._data._call(
            "search_registry_records",
            query=query,
            maxResults=max_results,
        )
        return resp.get("records", [])

    async def get_agent_card(self, agent_id: str) -> dict:
        """Get the agent card (public metadata) for a registered agent."""
        return await self._data._call("get_agent_card", agentId=agent_id)

    def close(self) -> None:
        self._control.close()
        self._data.close()
