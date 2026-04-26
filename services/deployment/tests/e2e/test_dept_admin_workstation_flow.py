"""E2E: dept-admin workstation cross-phase flow.

Runs Phases 1→5 sequentially in one async test function against:
  * real PostgreSQL (local; test creates + tears down its own DB)
  * in-process services wired against fake AWS clients

Why one function instead of four: pytest-asyncio + sqlalchemy asyncpg +
module-scoped engines + function-scoped sessions interact badly (each test
gets a fresh event loop by default, invalidating the engine's connection
pool). A single sequential flow reuses one event loop and one engine,
which is also a more accurate E2E model: Phase 4 needs Phase 3's output,
Phase 5 needs Phase 4's.

What this covers (in order):
  1. Migration 020 applies on init-schemas + 012 (Phase 1).
  2. core_domain.kb_build_service: create KB → data source → ingest → ready,
     plus the cross-account role rejection (Phase 2).
  3. system_generator.coding_agent_engine.commit_artifact auto-creates a
     tool_versions row + returns version_id (the UI-review bug we fixed).
  4. deployment.tool_lambda_builder: start_build → refresh → succeeded
     (Phase 4).
  5. deployment.tool_playground.invoke: executes fake Lambda, parses REPORT
     line, persists test_run (Phase 5).
"""

from __future__ import annotations

import base64
import io
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

WORKTREE_ROOT = Path(__file__).resolve().parents[4]
# a2tw_common is imported as-is. The three services share a top-level `app/`
# package name, so we can't put them all on sys.path — pytest would import
# one and shadow the others. Instead we load each service's module by file
# path via importlib at the point of use.
sys.path.insert(0, str(WORKTREE_ROOT / "packages" / "a2tw_common"))


def _use_service(service: str) -> None:
    """Swap sys.path to expose THIS service's `app` package exclusively.

    The three services each have a top-level ``app/`` directory; Python
    can only have one ``app`` package resolved at a time. We drop cached
    ``app*`` modules and rewire sys.path so the next ``import app.services...``
    finds the target service's code.
    """
    for existing in list(sys.path):
        if existing.startswith(str(WORKTREE_ROOT / "services")):
            sys.path.remove(existing)
    sys.path.insert(0, str(WORKTREE_ROOT / "services" / service))
    for key in list(sys.modules):
        if key == "app" or key.startswith("app."):
            del sys.modules[key]


# ── DB helpers ────────────────────────────────────────────────────────────

TEST_DB_NAME = f"a2tw_e2e_{uuid.uuid4().hex[:8]}"
PG_HOST = os.environ.get("PGHOST", "localhost")
PG_PORT = os.environ.get("PGPORT", "5432")
PG_USER = os.environ.get("PGUSER", os.environ.get("USER", "postgres"))
PG_PASSWORD = os.environ.get("PGPASSWORD", "")
DSN = f"postgresql+asyncpg://{PG_USER}:{PG_PASSWORD}@{PG_HOST}:{PG_PORT}/{TEST_DB_NAME}"


def _psql(dbname: str, *, sql: str = "", file: Path | None = None) -> subprocess.CompletedProcess:
    args = [
        "psql", "-h", PG_HOST, "-p", PG_PORT, "-U", PG_USER,
        "-d", dbname, "-v", "ON_ERROR_STOP=1", "-q",
    ]
    if file is not None:
        args += ["-f", str(file)]
    if sql:
        args += ["-c", sql]
    return subprocess.run(args, capture_output=True, text=True, check=False)


def _skip_if_no_postgres():
    if subprocess.run(["which", "psql"], capture_output=True).returncode != 0:
        pytest.skip("psql not on PATH")
    ping = _psql("postgres", sql="SELECT 1")
    if ping.returncode != 0:
        pytest.skip(f"No local Postgres reachable: {ping.stderr}")


# ── Fake AWS clients ──────────────────────────────────────────────────────


class FakeBedrockAgent:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self._ingestion_status = "IN_PROGRESS"

    def create_knowledge_base(self, **kw):
        self.calls.append(("create_knowledge_base", kw))
        return {"knowledgeBase": {
            "knowledgeBaseId": "kb-fake-001",
            "knowledgeBaseArn": "arn:aws:bedrock:us-east-1:111122223333:knowledge-base/kb-fake-001",
        }}

    def create_data_source(self, **kw):
        self.calls.append(("create_data_source", kw))
        return {"dataSource": {"dataSourceId": "ds-fake-001"}}

    def start_ingestion_job(self, **kw):
        self.calls.append(("start_ingestion_job", kw))
        self._ingestion_status = "IN_PROGRESS"
        return {"ingestionJob": {"ingestionJobId": "job-fake-001", "status": "STARTING"}}

    def get_ingestion_job(self, **kw):
        self.calls.append(("get_ingestion_job", kw))
        status = self._ingestion_status
        self._ingestion_status = "COMPLETE"
        return {"ingestionJob": {
            "ingestionJobId": "job-fake-001",
            "status": status,
            "statistics": {"numberOfDocumentsScanned": 4},
            "failureReasons": [],
        }}


class FakeS3:
    def __init__(self):
        self.store: dict[tuple[str, str], bytes] = {}

    def put_object(self, Bucket, Key, Body, **kw):
        self.store[(Bucket, Key)] = Body if isinstance(Body, bytes) else Body.encode()
        return {}

    def get_object(self, Bucket, Key, **kw):
        data = self.store.get((Bucket, Key))
        if data is None:
            from botocore.exceptions import ClientError
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": io.BytesIO(data)}

    def list_objects_v2(self, Bucket, Prefix="", **kw):
        matches = [k for (b, k) in self.store if b == Bucket and k.startswith(Prefix)]
        return {
            "KeyCount": len(matches),
            "Contents": [{"Key": k, "Size": len(self.store[(Bucket, k)])} for k in matches],
        }

    def delete_object(self, Bucket, Key, **kw):
        self.store.pop((Bucket, Key), None)
        return {}

    def delete_objects(self, Bucket, Delete, **kw):
        for o in Delete.get("Objects", []):
            self.store.pop((Bucket, o["Key"]), None)
        return {}

    def get_paginator(self, op):
        parent = self
        class _P:
            def paginate(self, **kw):
                yield parent.list_objects_v2(**kw)
        return _P()


class FakeCodeBuild:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    def start_build(self, **kw):
        self.calls.append(("start_build", kw))
        return {"build": {"id": "a2tw-tool-lambda-build:fake-build-001"}}

    def batch_get_builds(self, **kw):
        self.calls.append(("batch_get_builds", kw))
        return {"builds": [{
            "id": kw["ids"][0],
            "buildStatus": "SUCCEEDED",
            "phases": [{"phaseType": "BUILD", "phaseStatus": "SUCCEEDED", "durationInSeconds": 10}],
        }]}


class FakeLambda:
    def invoke(self, FunctionName, InvocationType, LogType, Payload, **kw):
        payload = json.loads(Payload.decode("utf-8")) if Payload else {}
        body = {"ok": True, "echo": payload}
        log = (
            "START RequestId: 123-abc\n"
            "INFO: handler called\n"
            "END RequestId: 123-abc\n"
            "REPORT RequestId: 123-abc\tDuration: 12.34 ms\t"
            "Billed Duration: 13 ms\tMemory Size: 512 MB\tMax Memory Used: 67 MB\n"
        )
        return {
            "StatusCode": 200,
            "FunctionError": None,
            "LogResult": base64.b64encode(log.encode()).decode(),
            "Payload": io.BytesIO(json.dumps(body).encode()),
        }


# ── Seeding ───────────────────────────────────────────────────────────────


async def _insert_user(session: AsyncSession, admin_id: str) -> None:
    # The identity.users table has many NOT NULL columns; introspect so this
    # stays robust across schema evolution. Fill non-nullable columns with
    # safe literal defaults by data type.
    cols = (await session.execute(
        text(
            "SELECT column_name, data_type, is_nullable, column_default"
            " FROM information_schema.columns"
            " WHERE table_schema = 'identity' AND table_name = 'users'"
        ),
    )).mappings().all()

    overrides = {
        "id": admin_id,
        "department": "Engineering",
        "role_level": 1,
        "email": f"admin-{admin_id[:8]}@example.com",
        "display_name": "admin",
        # The seeded dept_admin role from init-schemas.sql:1751.
        "role_id": "00000000-0000-0000-0000-000000000011",
    }
    type_defaults = {
        "uuid": "gen_random_uuid()",
        "text": "''",
        "character varying": "''",
        "jsonb": "'{}'::jsonb",
        "boolean": "false",
        "integer": "0",
        "bigint": "0",
        "timestamp with time zone": "NOW()",
    }
    col_list: list[str] = []
    val_list: list[str] = []
    params: dict = {}
    for c in cols:
        name = c["column_name"]
        if c["is_nullable"] == "YES" and name not in overrides:
            continue
        if c["column_default"] is not None and name not in overrides:
            continue
        col_list.append(name)
        if name in overrides:
            val_list.append(f":{name}")
            params[name] = overrides[name]
        else:
            val_list.append(type_defaults.get(c["data_type"], "''"))
    sql = f"INSERT INTO identity.users ({', '.join(col_list)}) VALUES ({', '.join(val_list)})"
    await session.execute(text(sql), params)


# ── The one big sequential test ───────────────────────────────────────────


@pytest.mark.asyncio
async def test_dept_admin_workstation_end_to_end(monkeypatch):
    _skip_if_no_postgres()

    # 1. Create DB + apply schema ------------------------------------------
    created = _psql("postgres", sql=f'CREATE DATABASE "{TEST_DB_NAME}"')
    if created.returncode != 0:
        pytest.skip(f"Could not create DB: {created.stderr}")
    try:
        assert _psql(TEST_DB_NAME, sql="CREATE EXTENSION IF NOT EXISTS pgcrypto").returncode == 0
        r = _psql(TEST_DB_NAME, file=WORKTREE_ROOT / "scripts" / "init-schemas.sql")
        assert r.returncode == 0, r.stderr
        r = _psql(TEST_DB_NAME, file=WORKTREE_ROOT / "scripts" / "migrations" / "012_tools_schema.sql")
        assert r.returncode == 0, r.stderr
        r = _psql(TEST_DB_NAME, file=WORKTREE_ROOT / "scripts" / "migrations" / "020_dept_admin_workstation.sql")
        assert r.returncode == 0, r.stderr

        # 2. Seed users/tools/dept_kb --------------------------------------
        monkeypatch.setenv("A2TW_ORG_AWS_ACCOUNT_IDS", "111122223333")
        monkeypatch.setenv("A2TW_TOOL_CODER_BUCKET", "a2tw-dev-source")
        monkeypatch.setenv("A2TW_TOOL_LAMBDA_EXECUTION_ROLE_ARN",
                           "arn:aws:iam::111122223333:role/a2tw-dept-tool-execution-role")
        monkeypatch.setenv("A2TW_TOOL_LAMBDA_BUILD_OUTPUT_BUCKET", "a2tw-dev-source")

        engine = create_async_engine(DSN, future=True)
        try:
            maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
            async with maker() as session:
                admin_id = str(uuid.uuid4())
                tool_id = str(uuid.uuid4())
                dept_kb_id = str(uuid.uuid4())

                await _insert_user(session, admin_id)
                await session.execute(
                    text(
                        "INSERT INTO governance.department_knowledge_bases"
                        " (id, department, name, source_type, created_by)"
                        " VALUES (:id, :dept, :name, 's3', :by)"
                    ),
                    {"id": dept_kb_id, "dept": "Engineering", "name": "Test KB", "by": admin_id},
                )
                await session.execute(
                    text(
                        "INSERT INTO tools.tools"
                        " (id, name, description, category, tool_type, owner_id)"
                        " VALUES (:id, 'e2e-tool', '', 'general',"
                        "  CAST('lambda' AS tools.tool_type), :owner)"
                    ),
                    {"id": tool_id, "owner": admin_id},
                )
                await session.commit()

                # 3. Phase 2 — Bedrock KB flow ---------------------------
                _use_service("core_domain")
                from app.services.kb_build_service import KbBuildService, KbBuildError

                fake_ba = FakeBedrockAgent()
                kb_svc = KbBuildService(session, bedrock_agent_client=fake_ba)

                # Confused-deputy: cross-account role rejected pre-API.
                with pytest.raises(KbBuildError, match="not in allowed org accounts"):
                    await kb_svc.create_bedrock_kb(
                        dept_kb_id=dept_kb_id, owner_id=admin_id,
                        name="evil", description="",
                        role_arn="arn:aws:iam::999988887777:role/Evil",
                        embedding_model_arn="arn:aws:bedrock:us-east-1::foundation-model/amazon.titan-embed-text-v2:0",
                        vector_store_type="s3_vectors",
                        vector_store_config={"bucket_arn": "arn:aws:s3:::my-vector-bucket"},
                    )
                assert fake_ba.calls == [], "Bedrock API should NOT fire for cross-account role"

                kb = await kb_svc.create_bedrock_kb(
                    dept_kb_id=dept_kb_id, owner_id=admin_id,
                    name="engineering-docs", description="docs",
                    role_arn="arn:aws:iam::111122223333:role/a2tw-bedrock-kb",
                    embedding_model_arn="arn:aws:bedrock:us-east-1::foundation-model/amazon.titan-embed-text-v2:0",
                    vector_store_type="s3_vectors",
                    vector_store_config={"bucket_arn": "arn:aws:s3:::my-vector-bucket"},
                )
                assert kb["bedrock_kb_id"] == "kb-fake-001"
                assert kb["status"] == "indexing"

                ds = await kb_svc.add_s3_data_source(
                    kb_id=kb["id"], name="docs-src",
                    s3_bucket="company-docs", s3_prefix="architecture/",
                )
                create_ds = next(c for (n, c) in fake_ba.calls if n == "create_data_source")
                assert create_ds["dataSourceConfiguration"]["s3Configuration"]["inclusionPrefixes"] == ["architecture/"]

                job = await kb_svc.start_ingestion_job(
                    kb_id=kb["id"], data_source_id=ds["id"], started_by=admin_id,
                )
                assert job["status"] == "starting"
                r1 = await kb_svc.refresh_ingestion_job(job_id=job["id"])
                assert r1["status"] == "in_progress"
                r2 = await kb_svc.refresh_ingestion_job(job_id=job["id"])
                assert r2["status"] == "complete"

                kb_status = (await session.execute(
                    text("SELECT status FROM knowledge.knowledge_bases WHERE id = :id"),
                    {"id": kb["id"]},
                )).scalar_one()
                assert kb_status == "ready"

                # 4. Phase 3 — coding agent commit ------------------------
                _use_service("system_generator")
                import app.services.coding_agent_engine as engine_mod

                sess = await engine_mod.create_session(
                    session, tool_id=tool_id, created_by=admin_id,
                )
                fake_s3 = FakeS3()
                fake_s3.store[
                    (sess["workspace_s3_bucket"], f"{sess['workspace_s3_prefix']}/handler.py")
                ] = b"def handler(event, context):\n    return {'ok': True}\n"

                with patch.object(engine_mod, "_s3_client", return_value=fake_s3):
                    commit = await engine_mod.commit_artifact(
                        session, session_id=sess["id"], runtime="python3.12",
                        handler="handler.handler", source="manual_edit",
                        uploaded_by=admin_id,
                    )
                assert "version_id" in commit and commit["version_id"]
                assert commit["file_count"] == 1

                # 5. Phase 4 — deploy ------------------------------------
                _use_service("deployment")
                from app.services.tool_lambda_builder import ToolLambdaBuilder

                fake_cb = FakeCodeBuild()
                fake_s3_deploy = FakeS3()
                builder = ToolLambdaBuilder(
                    session, codebuild_client=fake_cb, s3_client=fake_s3_deploy,
                )
                started = await builder.start_build(
                    tool_id=tool_id,
                    version_id=commit["version_id"],
                    artifact_id=commit["artifact_id"],
                    triggered_by=admin_id,
                )
                assert started["status"] == "building"

                # Provision the function_arn.txt the builder polls for.
                fn_arn = (
                    "arn:aws:lambda:us-east-1:111122223333:function:"
                    f"a2tw-dept-tool-{tool_id}"
                )
                fake_s3_deploy.store[
                    ("a2tw-dev-source", f"tool-builds/{started['id']}/function_arn.txt")
                ] = fn_arn.encode()

                refreshed = await builder.refresh_deployment(deployment_id=started["id"])
                assert refreshed["status"] == "succeeded"
                assert refreshed["lambda_function_arn"] == fn_arn

                # 6. Phase 5 — playground invoke --------------------------
                # Still in 'deployment' service (Phase 5 lives there too).
                from app.services.tool_playground import ToolPlaygroundService

                play = ToolPlaygroundService(session, lambda_client=FakeLambda())
                result = await play.invoke(
                    deployment_id=started["id"],
                    payload={"hello": "world"},
                    invoked_by=admin_id,
                )
                assert result["status"] == "succeeded"
                assert result["response"] == {"ok": True, "echo": {"hello": "world"}}
                assert result["duration_ms"] == 12
                assert result["memory_used_mb"] == 67

                # And the run row is persisted.
                persisted = (await session.execute(
                    text(
                        "SELECT status, duration_ms, memory_used_mb"
                        " FROM tools.tool_test_runs WHERE id = :id"
                    ),
                    {"id": result["id"]},
                )).mappings().first()
                assert persisted["status"] == "succeeded"
                assert persisted["duration_ms"] == 12
                assert persisted["memory_used_mb"] == 67
        finally:
            await engine.dispose()
    finally:
        _psql("postgres", sql=f'DROP DATABASE IF EXISTS "{TEST_DB_NAME}"')
