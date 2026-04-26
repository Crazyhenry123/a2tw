"""Bedrock Knowledge Base build service.

Thin wrapper over the `bedrock-agent` API — creates/updates Bedrock KBs with
S3 Vectors or OpenSearch Serverless storage, registers S3 data sources,
triggers ingestion jobs, and mirrors state into Postgres for the dept-admin
workstation UI.

Kendra is handled separately (`kendra_service.py`) — it is NOT a Bedrock KB
vector store; it is a parallel retrieval path that agents can subscribe to.

Design notes:
  * Boto3 is synchronous; wrap calls in `loop.run_in_executor` so FastAPI's
    event loop isn't blocked. Mirrors the pattern in
    services/credential/app/services/resource_discovery.py.
  * Every `bedrock-agent` call can fail with a ClientError (throttling, IAM,
    quota). We translate to HTTPException at the router layer; here we just
    raise the underlying exception and let the caller decide.
  * The DB row in `knowledge.knowledge_bases` is the source of truth for the
    platform — the Bedrock KB ARN/ID are stored there once the build succeeds.
"""

from __future__ import annotations

import asyncio
import hashlib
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

# Cap: at most 3 ingestion jobs per KB may be 'starting' or 'in_progress'
# simultaneously. Prevents a dept admin from flooding Bedrock with concurrent
# syncs (each billed per GB).
INGESTION_INFLIGHT_LIMIT = 3

_BOTO_CONFIG = Config(
    retries={"max_attempts": 3, "mode": "adaptive"},
    connect_timeout=5,
    read_timeout=30,
)

# Vector store types we support. Must match knowledge.kb_vector_store_type enum.
VECTOR_STORE_S3 = "s3_vectors"
VECTOR_STORE_OSS = "opensearch_serverless"
VECTOR_STORE_AURORA = "aurora_pgvector"
VECTOR_STORE_KENDRA = "kendra"
_BEDROCK_KB_STORES = {VECTOR_STORE_S3, VECTOR_STORE_OSS, VECTOR_STORE_AURORA}


class KbBuildError(Exception):
    """Raised when a Bedrock KB build step fails. Carries a user-safe message."""


class KbBuildService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        region: str = "us-east-1",
        bedrock_agent_client: Any | None = None,
    ) -> None:
        self.session = session
        self.region = region
        # Injectable for tests; default falls back to task-role credentials.
        self._agent = bedrock_agent_client or boto3.client(
            "bedrock-agent", region_name=region, config=_BOTO_CONFIG
        )

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    async def _run(self, fn, *args, **kwargs):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: fn(*args, **kwargs))

    def _build_storage_config(
        self, vector_store_type: str, vector_store_config: dict
    ) -> dict:
        """Build the Bedrock `storageConfiguration` block for CreateKnowledgeBase.

        Each vector-store type has its own required fields in Bedrock's API:
          * s3_vectors           -> storageConfiguration.type='S3_VECTORS'
          * opensearch_serverless-> storageConfiguration.type='OPENSEARCH_SERVERLESS'
          * aurora_pgvector      -> storageConfiguration.type='RDS'

        We validate presence of the minimum keys but let Bedrock do the final
        validation — its error messages are more precise than ours.
        """
        cfg = vector_store_config or {}
        if vector_store_type == VECTOR_STORE_S3:
            bucket_arn = cfg.get("bucket_arn")
            if not bucket_arn:
                raise KbBuildError(
                    "s3_vectors requires vector_store_config.bucket_arn "
                    "(e.g. arn:aws:s3:::my-bucket)"
                )
            # S3 ARNs have empty account field; caller-side bucket ownership
            # check happens at head_bucket time (Bedrock will 403 if not ours).
            try:
                validate_org_arn(bucket_arn, allow_empty_account=True, label="bucket_arn")
            except ValueError as e:
                raise KbBuildError(str(e)) from e
            return {
                "type": "S3_VECTORS",
                "s3VectorsConfiguration": {"vectorBucketArn": bucket_arn},
            }
        if vector_store_type == VECTOR_STORE_OSS:
            collection_arn = cfg.get("collection_arn")
            vector_index = cfg.get("vector_index_name")
            if not collection_arn or not vector_index:
                raise KbBuildError(
                    "opensearch_serverless requires vector_store_config.collection_arn "
                    "and vector_store_config.vector_index_name"
                )
            try:
                validate_org_arn(collection_arn, label="collection_arn")
            except ValueError as e:
                raise KbBuildError(str(e)) from e
            return {
                "type": "OPENSEARCH_SERVERLESS",
                "opensearchServerlessConfiguration": {
                    "collectionArn": collection_arn,
                    "vectorIndexName": vector_index,
                    "fieldMapping": cfg.get("field_mapping", {
                        "vectorField": "embedding",
                        "textField": "text",
                        "metadataField": "metadata",
                    }),
                },
            }
        if vector_store_type == VECTOR_STORE_AURORA:
            required = ("resource_arn", "credentials_secret_arn", "database_name", "table_name")
            missing = [k for k in required if not cfg.get(k)]
            if missing:
                raise KbBuildError(
                    f"aurora_pgvector requires vector_store_config: {', '.join(required)}"
                )
            try:
                validate_org_arn(cfg["resource_arn"], label="resource_arn")
                validate_org_arn(cfg["credentials_secret_arn"], label="credentials_secret_arn")
            except ValueError as e:
                raise KbBuildError(str(e)) from e
            return {
                "type": "RDS",
                "rdsConfiguration": {
                    "resourceArn": cfg["resource_arn"],
                    "credentialsSecretArn": cfg["credentials_secret_arn"],
                    "databaseName": cfg["database_name"],
                    "tableName": cfg["table_name"],
                    "fieldMapping": cfg.get("field_mapping", {
                        "primaryKeyField": "id",
                        "vectorField": "embedding",
                        "textField": "text",
                        "metadataField": "metadata",
                    }),
                },
            }
        raise KbBuildError(
            f"Unsupported Bedrock KB vector store: {vector_store_type}. "
            f"Use Kendra path for Kendra indexes."
        )

    # ------------------------------------------------------------------
    # Knowledge base lifecycle
    # ------------------------------------------------------------------

    async def create_bedrock_kb(
        self,
        *,
        dept_kb_id: str,
        owner_id: str,
        name: str,
        description: str,
        role_arn: str,
        embedding_model_arn: str,
        vector_store_type: str,
        vector_store_config: dict,
    ) -> dict:
        """Create a Bedrock KB and mirror it into knowledge.knowledge_bases.

        Returns the persisted row as a dict.
        """
        if vector_store_type not in _BEDROCK_KB_STORES:
            raise KbBuildError(
                "create_bedrock_kb only supports Bedrock KB vector stores; "
                "use create_kendra_retriever for Kendra"
            )

        try:
            validate_org_arn(role_arn, label="role_arn")
            # embedding_model_arn is a Bedrock foundation-model ARN with empty
            # account (e.g. arn:aws:bedrock:us-east-1::foundation-model/...).
            validate_org_arn(embedding_model_arn, allow_empty_account=True, label="embedding_model_arn")
        except ValueError as e:
            raise KbBuildError(str(e)) from e

        storage_config = self._build_storage_config(vector_store_type, vector_store_config)
        # Deterministic idempotency token — same (dept_kb_id, name) input yields
        # the same token. Bedrock's 8h idempotency window then deduplicates
        # retries from network timeouts or double-clicks.
        idem_token = hashlib.sha256(
            f"{dept_kb_id}:{name}".encode()
        ).hexdigest()[:32]

        try:
            resp = await self._run(
                self._agent.create_knowledge_base,
                name=name,
                description=description or name,
                roleArn=role_arn,
                knowledgeBaseConfiguration={
                    "type": "VECTOR",
                    "vectorKnowledgeBaseConfiguration": {
                        "embeddingModelArn": embedding_model_arn,
                    },
                },
                storageConfiguration=storage_config,
                clientToken=idem_token,
            )
        except ClientError as e:
            logger.exception("bedrock-agent CreateKnowledgeBase failed")
            raise KbBuildError(
                f"Bedrock CreateKnowledgeBase failed: "
                f"{sanitize_aws_error(e.response.get('Error', {}).get('Message', str(e)))}"
            ) from e

        kb = resp["knowledgeBase"]
        bedrock_kb_id = kb["knowledgeBaseId"]
        bedrock_kb_arn = kb["knowledgeBaseArn"]

        kb_row_id = str(uuid.uuid4())
        await self.session.execute(
            text(
                "INSERT INTO knowledge.knowledge_bases"
                " (id, owner_id, owner_type, name, description, source_type,"
                "  source_config, status, bedrock_kb_id, bedrock_kb_arn,"
                "  embedding_model_arn, vector_store_type, vector_store_config,"
                "  dept_kb_id)"
                " VALUES (:id, :oid, 'organization', :name, :desc, 'bedrock_kb',"
                "  CAST(:sc AS jsonb), 'indexing', :bid, :barn, :earn,"
                "  CAST(:vst AS knowledge.kb_vector_store_type),"
                "  CAST(:vsc AS jsonb), :dkb)"
            ),
            {
                "id": kb_row_id,
                "oid": owner_id,
                "name": name,
                "desc": description or "",
                "sc": json.dumps({"bedrock_kb_id": bedrock_kb_id}),
                "bid": bedrock_kb_id,
                "barn": bedrock_kb_arn,
                "earn": embedding_model_arn,
                "vst": vector_store_type,
                "vsc": json.dumps(vector_store_config or {}),
                "dkb": dept_kb_id,
            },
        )
        await self.session.commit()
        return {
            "id": kb_row_id,
            "bedrock_kb_id": bedrock_kb_id,
            "bedrock_kb_arn": bedrock_kb_arn,
            "status": "indexing",
            "vector_store_type": vector_store_type,
        }

    async def add_s3_data_source(
        self,
        *,
        kb_id: str,
        name: str,
        s3_bucket: str,
        s3_prefix: str = "",
        inclusion_prefixes: list[str] | None = None,
        exclusion_prefixes: list[str] | None = None,
        chunking_config: dict | None = None,
    ) -> dict:
        """Register an S3 data source on a Bedrock KB and persist it."""
        # Resolve bedrock_kb_id for the given internal kb_id.
        row = (
            await self.session.execute(
                text(
                    "SELECT bedrock_kb_id FROM knowledge.knowledge_bases WHERE id = :id"
                ),
                {"id": kb_id},
            )
        ).mappings().first()
        if not row or not row["bedrock_kb_id"]:
            raise KbBuildError("KB not found or has no Bedrock KB id")

        bucket_arn = f"arn:aws:s3:::{s3_bucket}"
        # Bedrock default: 300-token chunks, 20% overlap. Callers can override.
        chunking = chunking_config or {
            "chunkingStrategy": "FIXED_SIZE",
            "fixedSizeChunkingConfiguration": {"maxTokens": 300, "overlapPercentage": 20},
        }

        # Bedrock's s3Configuration supports inclusionPrefixes as a list. If the
        # caller gave a single s3_prefix but no explicit list, promote the prefix
        # into the list so Bedrock actually scopes ingestion to it. Empty prefix
        # ("") means "whole bucket" — pass no inclusionPrefixes in that case.
        effective_inclusion = (
            list(inclusion_prefixes)
            if inclusion_prefixes
            else ([s3_prefix] if s3_prefix else [])
        )

        try:
            resp = await self._run(
                self._agent.create_data_source,
                knowledgeBaseId=row["bedrock_kb_id"],
                name=name,
                dataSourceConfiguration={
                    "type": "S3",
                    "s3Configuration": {
                        "bucketArn": bucket_arn,
                        **({"inclusionPrefixes": effective_inclusion} if effective_inclusion else {}),
                    },
                },
                vectorIngestionConfiguration={"chunkingConfiguration": chunking},
            )
        except ClientError as e:
            logger.exception("bedrock-agent CreateDataSource failed")
            raise KbBuildError(
                f"Bedrock CreateDataSource failed: "
                f"{sanitize_aws_error(e.response.get('Error', {}).get('Message', str(e)))}"
            ) from e

        ds = resp["dataSource"]
        bedrock_ds_id = ds["dataSourceId"]

        ds_row_id = str(uuid.uuid4())
        await self.session.execute(
            text(
                "INSERT INTO knowledge.kb_data_sources"
                " (id, kb_id, source_type, bedrock_data_source_id, name,"
                "  s3_bucket, s3_prefix, inclusion_prefixes, exclusion_prefixes,"
                "  chunking_config)"
                " VALUES (:id, :kid, 's3', :bdsid, :name, :bucket, :prefix,"
                "  :inc, :exc, CAST(:ck AS jsonb))"
            ),
            {
                "id": ds_row_id,
                "kid": kb_id,
                "bdsid": bedrock_ds_id,
                "name": name,
                "bucket": s3_bucket,
                "prefix": s3_prefix,
                "inc": inclusion_prefixes or [],
                "exc": exclusion_prefixes or [],
                "ck": json.dumps(chunking),
            },
        )
        await self.session.commit()
        return {
            "id": ds_row_id,
            "bedrock_data_source_id": bedrock_ds_id,
            "name": name,
            "s3_bucket": s3_bucket,
            "s3_prefix": s3_prefix,
        }

    async def start_ingestion_job(
        self, *, kb_id: str, data_source_id: str, started_by: str
    ) -> dict:
        """Kick off a Bedrock ingestion job and persist the job row."""
        row = (
            await self.session.execute(
                text(
                    "SELECT kb.bedrock_kb_id, ds.bedrock_data_source_id"
                    " FROM knowledge.knowledge_bases kb"
                    " JOIN knowledge.kb_data_sources ds ON ds.kb_id = kb.id"
                    " WHERE kb.id = :kb AND ds.id = :ds"
                ),
                {"kb": kb_id, "ds": data_source_id},
            )
        ).mappings().first()
        if not row:
            raise KbBuildError("KB or data source not found")

        # In-flight cap: reject if too many jobs are already running on this KB.
        # Prevents a malicious dept admin from flooding Bedrock (each sync is
        # billed per-GB ingested).
        inflight = (
            await self.session.execute(
                text(
                    "SELECT COUNT(*) AS n FROM knowledge.kb_bedrock_ingestion_jobs"
                    " WHERE kb_id = :kb AND status IN ('starting', 'in_progress')"
                ),
                {"kb": kb_id},
            )
        ).scalar_one()
        if inflight >= INGESTION_INFLIGHT_LIMIT:
            raise KbBuildError(
                f"Too many ingestion jobs in flight for this KB "
                f"({inflight} ≥ {INGESTION_INFLIGHT_LIMIT}); wait for one to finish"
            )

        try:
            resp = await self._run(
                self._agent.start_ingestion_job,
                knowledgeBaseId=row["bedrock_kb_id"],
                dataSourceId=row["bedrock_data_source_id"],
            )
        except ClientError as e:
            logger.exception("bedrock-agent StartIngestionJob failed")
            raise KbBuildError(
                f"Bedrock StartIngestionJob failed: "
                f"{sanitize_aws_error(e.response.get('Error', {}).get('Message', str(e)))}"
            ) from e

        job = resp["ingestionJob"]
        job_row_id = str(uuid.uuid4())
        await self.session.execute(
            text(
                "INSERT INTO knowledge.kb_bedrock_ingestion_jobs"
                " (id, kb_id, data_source_id, bedrock_ingestion_job_id, status, started_by)"
                " VALUES (:id, :kb, :ds, :bj,"
                "  CAST(:st AS knowledge.ingestion_job_status), :by)"
            ),
            {
                "id": job_row_id,
                "kb": kb_id,
                "ds": data_source_id,
                "bj": job["ingestionJobId"],
                "st": _map_ingestion_status(job.get("status", "STARTING")),
                "by": started_by,
            },
        )
        await self.session.commit()
        return {
            "id": job_row_id,
            "bedrock_ingestion_job_id": job["ingestionJobId"],
            "status": _map_ingestion_status(job.get("status", "STARTING")),
        }

    async def refresh_ingestion_job(self, *, job_id: str) -> dict:
        """Poll Bedrock for the latest status of a persisted job and sync DB."""
        row = (
            await self.session.execute(
                text(
                    "SELECT j.id, j.bedrock_ingestion_job_id,"
                    " kb.bedrock_kb_id, ds.bedrock_data_source_id"
                    " FROM knowledge.kb_bedrock_ingestion_jobs j"
                    " JOIN knowledge.knowledge_bases kb ON kb.id = j.kb_id"
                    " JOIN knowledge.kb_data_sources ds ON ds.id = j.data_source_id"
                    " WHERE j.id = :id"
                ),
                {"id": job_id},
            )
        ).mappings().first()
        if not row:
            raise KbBuildError("Ingestion job not found")

        try:
            resp = await self._run(
                self._agent.get_ingestion_job,
                knowledgeBaseId=row["bedrock_kb_id"],
                dataSourceId=row["bedrock_data_source_id"],
                ingestionJobId=row["bedrock_ingestion_job_id"],
            )
        except ClientError as e:
            logger.exception("bedrock-agent GetIngestionJob failed")
            raise KbBuildError(
                f"Bedrock GetIngestionJob failed: "
                f"{sanitize_aws_error(e.response.get('Error', {}).get('Message', str(e)))}"
            ) from e

        job = resp["ingestionJob"]
        status = _map_ingestion_status(job.get("status", "IN_PROGRESS"))
        stats = job.get("statistics") or {}
        failure_reasons = job.get("failureReasons") or []
        completed = status in ("complete", "failed")

        await self.session.execute(
            text(
                "UPDATE knowledge.kb_bedrock_ingestion_jobs"
                " SET status = CAST(:st AS knowledge.ingestion_job_status),"
                "     statistics = CAST(:stats AS jsonb),"
                "     failure_reasons = :reasons,"
                "     completed_at = CASE WHEN :done THEN NOW() ELSE completed_at END"
                " WHERE id = :id"
            ),
            {
                "st": status,
                "stats": json.dumps(stats, default=str),
                "reasons": failure_reasons,
                "done": completed,
                "id": job_id,
            },
        )

        if status == "complete":
            # Mark the KB as ready once any ingestion completes successfully.
            await self.session.execute(
                text(
                    "UPDATE knowledge.knowledge_bases"
                    " SET status = 'ready', last_indexed_at = NOW()"
                    " WHERE id = (SELECT kb_id FROM knowledge.kb_bedrock_ingestion_jobs WHERE id = :id)"
                ),
                {"id": job_id},
            )

        await self.session.commit()
        return {"id": job_id, "status": status, "statistics": stats, "failure_reasons": failure_reasons}


# ---------------------------------------------------------------------------
# Bedrock API status → our enum
# ---------------------------------------------------------------------------

_STATUS_MAP = {
    "STARTING": "starting",
    "IN_PROGRESS": "in_progress",
    "COMPLETE": "complete",
    "FAILED": "failed",
    "STOPPING": "in_progress",
    "STOPPED": "failed",
}


def _map_ingestion_status(bedrock_status: str) -> str:
    return _STATUS_MAP.get(bedrock_status, "in_progress")
