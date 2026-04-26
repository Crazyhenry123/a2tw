"""Client for Amazon Bedrock AgentCore Memory service.

Control plane: create/manage memory stores.
Data plane:    CRUD memory records, semantic retrieval, extraction jobs.
"""

from __future__ import annotations

import logging
from typing import Any

from a2tw_common.clients.aws._base import AWSClientBase

logger = logging.getLogger(__name__)


class AgentCoreMemoryClient:
    """Manage agent memory stores and records.

    Usage::

        client = AgentCoreMemoryClient(region="us-east-1")

        # Create a memory store for a workspace
        memory_id = await client.create_memory(name="ws-001-memory")

        # Store records
        await client.batch_create_records(
            memory_id=memory_id,
            records=[
                {"content": {"text": "User prefers concise responses"}, "memoryType": "SEMANTIC"},
            ],
        )

        # Retrieve relevant memories
        results = await client.retrieve(
            memory_id=memory_id,
            query="What are the user's preferences?",
        )
    """

    def __init__(self, region: str = "us-east-1", endpoint_url: str | None = None) -> None:
        self._control = AWSClientBase(
            "bedrock-agentcore-control", region=region, endpoint_url=endpoint_url,
        )
        self._data = AWSClientBase(
            "bedrock-agentcore", region=region, endpoint_url=endpoint_url,
        )

    # ── Memory Store Management (control plane) ────────────────────────

    async def create_memory(self, name: str, **kwargs) -> str:
        """Create a memory store. Returns memory ID."""
        kwargs["name"] = name
        resp = await self._control._call("create_memory", **kwargs)
        memory_id = resp.get("memoryId") or resp.get("memory", {}).get("memoryId") or resp.get("name") or resp.get("id") or name
        logger.info("Created memory store: id=%s name=%s", memory_id, name)
        return memory_id

    async def get_memory(self, memory_id: str) -> dict:
        return await self._control._call("get_memory", memoryId=memory_id)

    async def update_memory(self, memory_id: str, **kwargs) -> dict:
        kwargs["memoryId"] = memory_id
        return await self._control._call("update_memory", **kwargs)

    async def delete_memory(self, memory_id: str) -> None:
        await self._control._call("delete_memory", memoryId=memory_id)
        logger.info("Deleted memory store: id=%s", memory_id)

    async def list_memories(self, max_results: int = 50) -> list[dict]:
        resp = await self._control._call("list_memories", maxResults=max_results)
        return resp.get("memories", [])

    # ── Memory Records (data plane) ────────────────────────────────────

    async def batch_create_records(self, memory_id: str, records: list[dict]) -> dict:
        """Create multiple memory records at once."""
        return await self._data._call(
            "batch_create_memory_records",
            memoryId=memory_id,
            records=records,
        )

    async def batch_update_records(self, memory_id: str, records: list[dict]) -> dict:
        return await self._data._call(
            "batch_update_memory_records",
            memoryId=memory_id,
            records=records,
        )

    async def batch_delete_records(self, memory_id: str, record_ids: list[str]) -> dict:
        return await self._data._call(
            "batch_delete_memory_records",
            memoryId=memory_id,
            recordIds=record_ids,
        )

    async def get_record(self, memory_id: str, record_id: str) -> dict:
        return await self._data._call(
            "get_memory_record",
            memoryId=memory_id,
            recordId=record_id,
        )

    async def list_records(self, memory_id: str, max_results: int = 100) -> list[dict]:
        resp = await self._data._call(
            "list_memory_records",
            memoryId=memory_id,
            maxResults=max_results,
        )
        return resp.get("records", [])

    async def delete_record(self, memory_id: str, record_id: str) -> None:
        await self._data._call(
            "delete_memory_record",
            memoryId=memory_id,
            recordId=record_id,
        )

    # ── Semantic Retrieval ─────────────────────────────────────────────

    async def retrieve(
        self,
        memory_id: str,
        query: str,
        max_results: int = 10,
    ) -> list[dict]:
        """Retrieve relevant memory records by semantic search."""
        resp = await self._data._call(
            "retrieve_memory_records",
            memoryId=memory_id,
            query=query,
            maxResults=max_results,
        )
        return resp.get("records", [])

    # ── Memory Extraction ──────────────────────────────────────────────

    async def start_extraction_job(self, memory_id: str, **kwargs) -> str:
        """Start automatic memory extraction from conversation. Returns job ID."""
        kwargs["memoryId"] = memory_id
        resp = await self._data._call("start_memory_extraction_job", **kwargs)
        job_id = resp.get("jobId", "")
        logger.info("Started memory extraction: memory=%s job=%s", memory_id, job_id)
        return job_id

    async def list_extraction_jobs(self, memory_id: str) -> list[dict]:
        resp = await self._data._call(
            "list_memory_extraction_jobs",
            memoryId=memory_id,
        )
        return resp.get("jobs", [])

    def close(self) -> None:
        self._control.close()
        self._data.close()
