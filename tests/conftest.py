"""Shared pytest fixtures for all test suites."""

import os
import uuid

import httpx
import pytest

ALB = os.environ.get("ALB", "http://alb.example.com")
ADMIN_ID = "00000000-0000-0000-0000-000000000100"
TIMEOUT = 30.0


@pytest.fixture
def alb_url():
    return ALB


@pytest.fixture
def admin_headers():
    return {"X-Dev-User-Id": ADMIN_ID}


@pytest.fixture
def user_headers():
    """Create a fresh test user via dev-login and return headers."""
    tag = f"test-{uuid.uuid4().hex[:8]}"
    resp = httpx.post(f"{ALB}/api/v1/auth/dev-login", json={
        "email": f"{tag}@test.com",
        "display_name": "Test User",
        "department": "Engineering",
        "job_title": "Tester",
    }, timeout=TIMEOUT)
    if resp.status_code == 200:
        uid = resp.json().get("user_id", resp.json().get("id", ""))
        return {"X-Dev-User-Id": uid}
    # Fallback to admin
    return {"X-Dev-User-Id": ADMIN_ID}


@pytest.fixture
def create_data_source(admin_headers):
    """Create a test data source and clean up after."""
    created_ids = []

    def _create(source_type="s3_prefix", name=None, **kwargs):
        ds_name = name or f"test-ds-{uuid.uuid4().hex[:8]}"
        configs = {
            "s3_prefix": {"bucket": "test-bucket", "prefix": "data/"},
            "dynamodb_table": {"table_name": "test-table"},
            "bedrock_kb": {"kb_id": "KB-TEST-001"},
            "rds_database": {"instance_id": "test-db", "database_name": "testdb"},
            "opensearch_index": {"domain_name": "test-os", "index_name": "test-idx"},
        }
        resp = httpx.post(f"{ALB}/api/v1/data-sources", json={
            "name": ds_name,
            "description": f"Test data source ({source_type})",
            "source_type": source_type,
            "source_config": configs.get(source_type, {}),
            **kwargs,
        }, headers=admin_headers, timeout=TIMEOUT)
        assert resp.status_code == 201, f"Failed to create DS: {resp.text}"
        ds = resp.json()
        created_ids.append(ds["id"])
        return ds

    yield _create

    # Cleanup
    for ds_id in created_ids:
        httpx.delete(f"{ALB}/api/v1/data-sources/{ds_id}", headers=admin_headers, timeout=TIMEOUT)


@pytest.fixture
def create_session(admin_headers):
    """Create a test Expert Agent session."""
    def _create(workspace_id="00000000-0000-0000-0000-000000000001"):
        resp = httpx.post(f"{ALB}/api/v1/sessions", json={
            "workspace_id": workspace_id,
        }, headers=admin_headers, timeout=TIMEOUT)
        assert resp.status_code == 201, f"Failed to create session: {resp.text}"
        return resp.json()

    return _create
