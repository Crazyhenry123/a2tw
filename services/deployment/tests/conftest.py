"""Shared fixtures for deployment-service unit + e2e tests."""

from __future__ import annotations

import io
import json
import uuid
from contextlib import asynccontextmanager
from typing import Any

import pytest


# ── Fixture: fake S3 client ──────────────────────────────────────────


class FakeS3Client:
    """In-memory stand-in for a boto3 S3 client."""

    def __init__(self, seed: dict[tuple[str, str], bytes] | None = None):
        self.store: dict[tuple[str, str], dict] = {}
        for (bucket, key), data in (seed or {}).items():
            self.store[(bucket, key)] = {"Body": data, "ContentType": "application/octet-stream"}
        self.put_calls: list[dict] = []

    def put_object(self, Bucket: str, Key: str, Body: bytes, ContentType: str = "application/octet-stream", **kwargs):
        self.put_calls.append({"Bucket": Bucket, "Key": Key, "Body": Body, "ContentType": ContentType})
        self.store[(Bucket, Key)] = {"Body": Body, "ContentType": ContentType}
        return {"ETag": "fake"}

    def get_object(self, Bucket: str, Key: str, **kwargs):
        record = self.store.get((Bucket, Key))
        if record is None:
            raise Exception(f"NoSuchKey: s3://{Bucket}/{Key}")
        return {"Body": io.BytesIO(record["Body"]), "ContentType": record["ContentType"]}


@pytest.fixture
def fake_s3():
    return FakeS3Client()


# ── Fixture: fake SQLAlchemy-like async session ──────────────────────


class FakeMappingRow(dict):
    """Dict subclass that behaves like SQLAlchemy's RowMapping."""

    def __getitem__(self, key):
        return super().__getitem__(key)


class FakeResult:
    def __init__(self, rows: list[dict]):
        self._rows = rows

    def mappings(self):
        return self

    def first(self):
        return FakeMappingRow(self._rows[0]) if self._rows else None

    def __iter__(self):
        return iter(FakeMappingRow(r) for r in self._rows)


class FakeSession:
    """Minimal async session: routes queries by keyword to canned rows."""

    def __init__(self, query_responses: dict[str, list[dict]] | None = None):
        # Map substring-of-SQL → rows
        self.query_responses = query_responses or {}
        self.executed: list[tuple[str, dict]] = []
        self.committed = 0

    async def execute(self, stmt, params: dict | None = None):
        sql = str(stmt)
        self.executed.append((sql, params or {}))
        for needle, rows in self.query_responses.items():
            if needle in sql:
                return FakeResult(rows)
        return FakeResult([])

    async def commit(self):
        self.committed += 1

    async def close(self):
        pass


@pytest.fixture
def fake_session_factory():
    """Returns a factory that always yields the same configured FakeSession."""

    def _factory(query_responses: dict[str, list[dict]] | None = None):
        session = FakeSession(query_responses)

        def _make():
            return session

        return _make, session

    return _factory


# ── Fixture: sample ProposalV2 ───────────────────────────────────────


@pytest.fixture
def sample_proposal_v2():
    return {
        "schema_version": "v2",
        "id": str(uuid.uuid4()),
        "workspace_id": str(uuid.uuid4()),
        "agents": [
            {
                "name": "researcher",
                "role": "executor",
                "system_prompt": "You research topics thoroughly.",
                "model_id": "us.anthropic.claude-sonnet-4-6-v1",
                # Post-Phase-1: skill refs must be authorized UUIDs drawn
                # from governance.department_skill_selections. The shared
                # fixture keeps skills empty so non-skill-focused tests
                # don't have to seed a full authorization chain. Skill
                # resolution tests use their own fixtures.
                "skills": [],
                "mcp_servers": ["mcp-xyz"],
                "knowledge_bases": ["kb-123"],
                "data_sources": ["ds-456"],
                "guardrails": ["gr-789"],
                "memory_config": {"ttl_days": 7},
                "tools": [],
            },
            {
                "name": "writer",
                "role": "executor",
                "system_prompt": "You synthesize findings into reports.",
                "model_id": "us.anthropic.claude-sonnet-4-6-v1",
                "skills": [],
                "mcp_servers": [],
                "knowledge_bases": [],
                "data_sources": [],
                "guardrails": ["gr-789"],
                "memory_config": {},
                "tools": [],
            },
            {
                "name": "coordinator",
                "role": "supervisor",
                "system_prompt": "You delegate to researcher and writer.",
                "model_id": "us.anthropic.claude-sonnet-4-6-v1",
                "skills": [],
                "mcp_servers": [],
                "knowledge_bases": [],
                "data_sources": [],
                "guardrails": [],
                "memory_config": {},
                "tools": [],
            },
        ],
        "topology": {
            "type": "supervisor_executor",
            "entry_agent": "coordinator",
            "connections": [
                {"from": "coordinator", "to": "researcher"},
                {"from": "coordinator", "to": "writer"},
            ],
        },
        "runtime_config": {
            "timeout_seconds": 900,
            "max_concurrent_sessions": 20,
            "network_mode": "PUBLIC",
            "environment_variables": {"LOG_LEVEL": "INFO"},
        },
        "policies": [
            "permit(principal, action, resource) when { principal.department == \"Engineering\" };",
            "gr-789",
        ],
        "resource_estimate": {
            "cost_per_invocation_usd": 0.042,
            "tokens": 12000,
            "execution_time_s": 30,
        },
        "status": "confirmed",
    }
