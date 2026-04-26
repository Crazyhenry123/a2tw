"""Kendra integration — registers an existing Kendra index as a retrieval
source for dept-admin agents.

Kendra is NOT a Bedrock KB vector store (despite often being grouped with
Bedrock). It's a separate managed-retrieval service with its own data sources.
This module covers only the "register-existing-index" path — we don't create
Kendra indexes on the user's behalf since they are expensive ($810+/mo).
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.aws_arn_guard import sanitize_aws_error, validate_org_arn

logger = logging.getLogger(__name__)

_BOTO_CONFIG = Config(
    retries={"max_attempts": 3, "mode": "adaptive"},
    connect_timeout=5,
    read_timeout=15,
)


class KendraError(Exception):
    pass


class KendraService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        region: str = "us-east-1",
        kendra_client: Any | None = None,
    ) -> None:
        self.session = session
        self.region = region
        self._kendra = kendra_client or boto3.client(
            "kendra", region_name=region, config=_BOTO_CONFIG
        )

    async def _run(self, fn, *args, **kwargs):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: fn(*args, **kwargs))

    async def register_existing_index(
        self,
        *,
        dept_kb_id: str,
        owner_id: str,
        name: str,
        description: str,
        kendra_index_id: str,
    ) -> dict:
        """Verify a Kendra index exists, then mirror it as a knowledge_bases row."""
        try:
            idx = await self._run(self._kendra.describe_index, Id=kendra_index_id)
        except ClientError as e:
            raise KendraError(
                f"Kendra DescribeIndex failed: "
                f"{sanitize_aws_error(e.response.get('Error', {}).get('Message', str(e)))}"
            ) from e

        if idx.get("Status") not in ("ACTIVE", "UPDATING"):
            raise KendraError(
                f"Kendra index {kendra_index_id} is not ACTIVE (current: {idx.get('Status')})"
            )
        # Confused-deputy defense: the dept admin provides just the opaque
        # IndexId, which boto3 will happily describe even if the index lives
        # in another account the task role can reach. Pull the full IndexArn
        # from the response and validate it's in our org.
        index_arn = idx.get("IndexArn")
        if not index_arn:
            raise KendraError("Kendra DescribeIndex response missing IndexArn")
        try:
            validate_org_arn(index_arn, label="kendra_index_arn")
        except ValueError as e:
            raise KendraError(str(e)) from e

        kb_row_id = str(uuid.uuid4())
        await self.session.execute(
            text(
                "INSERT INTO knowledge.knowledge_bases"
                " (id, owner_id, owner_type, name, description, source_type,"
                "  source_config, status, kendra_index_id, vector_store_type,"
                "  dept_kb_id)"
                " VALUES (:id, :oid, 'organization', :name, :desc,"
                "  CAST('kendra' AS knowledge.kb_source_type),"
                "  CAST(:sc AS jsonb), 'ready', :kid,"
                "  CAST('kendra' AS knowledge.kb_vector_store_type), :dkb)"
            ),
            {
                "id": kb_row_id,
                "oid": owner_id,
                "name": name,
                "desc": description or "",
                "sc": json.dumps({"kendra_index_id": kendra_index_id}),
                "kid": kendra_index_id,
                "dkb": dept_kb_id,
            },
        )
        await self.session.commit()
        return {
            "id": kb_row_id,
            "kendra_index_id": kendra_index_id,
            "status": "ready",
            "vector_store_type": "kendra",
        }
