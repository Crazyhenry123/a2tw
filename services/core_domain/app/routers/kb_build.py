"""Bedrock Knowledge Base build routes — dept-admin workstation.

All routes require dept_admin scope. KB resources are scoped to the admin's
department via the `dept_kb_id` link to governance.department_knowledge_bases.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.audit import AuditLogger
from a2tw_common.dept_scope import assert_owner_dept_scope
from a2tw_common.dependencies import require_dept_admin
from app.dependencies import get_session
from app.services.kb_build_service import (
    KbBuildError,
    KbBuildService,
    VECTOR_STORE_AURORA,
    VECTOR_STORE_KENDRA,
    VECTOR_STORE_OSS,
    VECTOR_STORE_S3,
)
from app.services.kendra_service import KendraError, KendraService

router = APIRouter(prefix="/kb-build", tags=["kb-build"])


# ---------------------------------------------------------------------------
# Request bodies
# ---------------------------------------------------------------------------


class BedrockKbCreateBody(BaseModel):
    dept_kb_id: str = Field(..., description="governance.department_knowledge_bases row to link")
    name: str = Field(..., min_length=1, max_length=255)
    description: str = Field("", max_length=2048)
    role_arn: str = Field(..., description="IAM role Bedrock will assume to access S3/embedding model")
    embedding_model_arn: str = Field(..., description="Bedrock foundation model ARN, e.g. titan-embed-text-v2")
    vector_store_type: str = Field(..., description=f"One of: {VECTOR_STORE_S3}, {VECTOR_STORE_OSS}, {VECTOR_STORE_AURORA}")
    vector_store_config: dict = Field(default_factory=dict)


class KbDataSourceCreateBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    # S3 bucket names: 3-63 chars per AWS spec. DB column is wider (255) to
    # leave room for future ARN storage; body validation stays strict.
    s3_bucket: str = Field(..., min_length=3, max_length=63)
    s3_prefix: str = Field("", max_length=1024)
    inclusion_prefixes: list[str] | None = None
    exclusion_prefixes: list[str] | None = None
    chunking_config: dict | None = None


class KendraRegisterBody(BaseModel):
    dept_kb_id: str
    name: str = Field(..., min_length=1, max_length=255)
    description: str = Field("", max_length=2048)
    kendra_index_id: str = Field(..., min_length=1, max_length=128)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _assert_dept_kb_scope(session: AsyncSession, admin: dict, dept_kb_id: str) -> str:
    """Verify admin can operate on this dept KB, return its department."""
    row = await assert_owner_dept_scope(
        session, admin,
        sql="SELECT department FROM governance.department_knowledge_bases WHERE id = :id",
        params={"id": dept_kb_id},
        not_found_detail="Department KB not found",
    )
    return row["department"]


async def _assert_kb_dept_scope(session: AsyncSession, admin: dict, kb_id: str) -> None:
    """Verify admin can touch this knowledge_bases row via its dept_kb link."""
    await assert_owner_dept_scope(
        session, admin,
        sql=(
            "SELECT dkb.department"
            " FROM knowledge.knowledge_bases kb"
            " JOIN governance.department_knowledge_bases dkb ON dkb.id = kb.dept_kb_id"
            " WHERE kb.id = :id"
        ),
        params={"id": kb_id},
        not_found_detail="Knowledge base not found",
    )


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("/bedrock/knowledge-bases", status_code=201)
async def create_bedrock_kb(
    body: BedrockKbCreateBody,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Create a Bedrock KB against S3 Vectors / OpenSearch Serverless / Aurora pgvector."""
    await _assert_dept_kb_scope(session, admin, body.dept_kb_id)
    svc = KbBuildService(session)
    try:
        result = await svc.create_bedrock_kb(
            dept_kb_id=body.dept_kb_id,
            owner_id=admin["id"],
            name=body.name,
            description=body.description,
            role_arn=body.role_arn,
            embedding_model_arn=body.embedding_model_arn,
            vector_store_type=body.vector_store_type,
            vector_store_config=body.vector_store_config,
        )
    except KbBuildError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    await AuditLogger(session).log(
        admin, "kb.bedrock.create", "knowledge_base", result["id"],
        {"vector_store_type": body.vector_store_type},
    )
    return result


@router.post("/bedrock/knowledge-bases/{kb_id}/data-sources", status_code=201)
async def add_kb_data_source(
    kb_id: str,
    body: KbDataSourceCreateBody,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Add an S3 data source to a Bedrock KB."""
    await _assert_kb_dept_scope(session, admin, kb_id)
    svc = KbBuildService(session)
    try:
        result = await svc.add_s3_data_source(
            kb_id=kb_id,
            name=body.name,
            s3_bucket=body.s3_bucket,
            s3_prefix=body.s3_prefix,
            inclusion_prefixes=body.inclusion_prefixes,
            exclusion_prefixes=body.exclusion_prefixes,
            chunking_config=body.chunking_config,
        )
    except KbBuildError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    await AuditLogger(session).log(
        admin, "kb.data_source.create", "knowledge_base", kb_id, {"s3_bucket": body.s3_bucket},
    )
    return result


@router.post("/bedrock/knowledge-bases/{kb_id}/data-sources/{ds_id}/ingest", status_code=202)
async def start_ingestion(
    kb_id: str,
    ds_id: str,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Kick off an ingestion sync."""
    await _assert_kb_dept_scope(session, admin, kb_id)
    svc = KbBuildService(session)
    try:
        result = await svc.start_ingestion_job(
            kb_id=kb_id, data_source_id=ds_id, started_by=admin["id"]
        )
    except KbBuildError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    await AuditLogger(session).log(
        admin, "kb.ingest.start", "knowledge_base", kb_id, {"data_source_id": ds_id},
    )
    return result


@router.get("/bedrock/ingestion-jobs/{job_id}")
async def get_ingestion_job(
    job_id: str,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Poll Bedrock for job status and return the refreshed row."""
    # Dept scope via the job's KB.
    kb_row = (
        await session.execute(
            text(
                "SELECT kb_id FROM knowledge.kb_bedrock_ingestion_jobs WHERE id = :id"
            ),
            {"id": job_id},
        )
    ).mappings().first()
    if not kb_row:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    await _assert_kb_dept_scope(session, admin, kb_row["kb_id"])

    svc = KbBuildService(session)
    try:
        return await svc.refresh_ingestion_job(job_id=job_id)
    except KbBuildError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/kendra/register", status_code=201)
async def register_kendra_index(
    body: KendraRegisterBody,
    admin: dict = Depends(require_dept_admin),
    session: AsyncSession = Depends(get_session),
):
    """Register an existing Kendra index as a dept KB retriever."""
    await _assert_dept_kb_scope(session, admin, body.dept_kb_id)
    svc = KendraService(session)
    try:
        result = await svc.register_existing_index(
            dept_kb_id=body.dept_kb_id,
            owner_id=admin["id"],
            name=body.name,
            description=body.description,
            kendra_index_id=body.kendra_index_id,
        )
    except KendraError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    await AuditLogger(session).log(
        admin, "kb.kendra.register", "knowledge_base", result["id"],
        {"kendra_index_id": body.kendra_index_id},
    )
    return result
