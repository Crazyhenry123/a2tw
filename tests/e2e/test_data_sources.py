"""E2E tests for Data Sources — CRUD, binding, filtering.

Requires: deployed services on ALB.
Run: ALB=http://a2tw-dev-... pytest tests/e2e/test_data_sources.py -v
"""

import uuid

import httpx
import pytest

from tests.conftest import ALB, ADMIN_ID, TIMEOUT


def headers():
    return {"X-Dev-User-Id": ADMIN_ID}


class TestDataSourceCRUD:
    """Full CRUD lifecycle for data sources."""

    def test_create_s3_prefix(self):
        resp = httpx.post(f"{ALB}/api/v1/data-sources", json={
            "name": f"test-s3-{uuid.uuid4().hex[:8]}",
            "description": "Test S3 data source",
            "source_type": "s3_prefix",
            "source_config": {"bucket": "test-bucket", "prefix": "data/"},
        }, headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 201
        ds = resp.json()
        assert ds["source_type"] == "s3_prefix"
        assert ds["source_config"]["bucket"] == "test-bucket"
        assert ds["status"] == "active"
        # Cleanup
        httpx.delete(f"{ALB}/api/v1/data-sources/{ds['id']}", headers=headers(), timeout=TIMEOUT)

    def test_create_dynamodb_table(self):
        resp = httpx.post(f"{ALB}/api/v1/data-sources", json={
            "name": f"test-ddb-{uuid.uuid4().hex[:8]}",
            "source_type": "dynamodb_table",
            "source_config": {"table_name": "events"},
        }, headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 201
        ds = resp.json()
        assert ds["source_type"] == "dynamodb_table"
        httpx.delete(f"{ALB}/api/v1/data-sources/{ds['id']}", headers=headers(), timeout=TIMEOUT)

    def test_create_bedrock_kb(self):
        resp = httpx.post(f"{ALB}/api/v1/data-sources", json={
            "name": f"test-kb-{uuid.uuid4().hex[:8]}",
            "source_type": "bedrock_kb",
            "source_config": {"kb_id": "TEST-KB"},
        }, headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 201
        httpx.delete(f"{ALB}/api/v1/data-sources/{resp.json()['id']}", headers=headers(), timeout=TIMEOUT)

    def test_get_data_source(self):
        # Create
        resp = httpx.post(f"{ALB}/api/v1/data-sources", json={
            "name": f"test-get-{uuid.uuid4().hex[:8]}",
            "source_type": "s3_prefix",
            "source_config": {"bucket": "b", "prefix": "p/"},
        }, headers=headers(), timeout=TIMEOUT)
        ds_id = resp.json()["id"]

        # Get
        resp = httpx.get(f"{ALB}/api/v1/data-sources/{ds_id}", headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        assert resp.json()["id"] == ds_id
        assert resp.json()["mob_ids"] == []
        assert resp.json()["workspace_ids"] == []

        httpx.delete(f"{ALB}/api/v1/data-sources/{ds_id}", headers=headers(), timeout=TIMEOUT)

    def test_update_data_source(self):
        resp = httpx.post(f"{ALB}/api/v1/data-sources", json={
            "name": f"test-upd-{uuid.uuid4().hex[:8]}",
            "source_type": "s3_prefix",
            "source_config": {"bucket": "b", "prefix": "p/"},
        }, headers=headers(), timeout=TIMEOUT)
        ds_id = resp.json()["id"]

        # Update description
        resp = httpx.patch(f"{ALB}/api/v1/data-sources/{ds_id}", json={
            "description": "Updated description",
        }, headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        assert resp.json()["description"] == "Updated description"

        httpx.delete(f"{ALB}/api/v1/data-sources/{ds_id}", headers=headers(), timeout=TIMEOUT)

    def test_delete_data_source(self):
        resp = httpx.post(f"{ALB}/api/v1/data-sources", json={
            "name": f"test-del-{uuid.uuid4().hex[:8]}",
            "source_type": "dynamodb_table",
            "source_config": {"table_name": "t"},
        }, headers=headers(), timeout=TIMEOUT)
        ds_id = resp.json()["id"]

        resp = httpx.delete(f"{ALB}/api/v1/data-sources/{ds_id}", headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 204

        # Verify deleted
        resp = httpx.get(f"{ALB}/api/v1/data-sources/{ds_id}", headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 404

    def test_list_with_type_filter(self):
        # Create one of each type
        ids = []
        for stype, config in [("s3_prefix", {"bucket": "b", "prefix": "p/"}), ("dynamodb_table", {"table_name": "t"})]:
            resp = httpx.post(f"{ALB}/api/v1/data-sources", json={
                "name": f"test-filter-{uuid.uuid4().hex[:8]}",
                "source_type": stype,
                "source_config": config,
            }, headers=headers(), timeout=TIMEOUT)
            ids.append(resp.json()["id"])

        # Filter by s3_prefix
        resp = httpx.get(f"{ALB}/api/v1/data-sources", params={"source_type": "s3_prefix"},
                        headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert all(i["source_type"] == "s3_prefix" for i in items)

        for ds_id in ids:
            httpx.delete(f"{ALB}/api/v1/data-sources/{ds_id}", headers=headers(), timeout=TIMEOUT)


class TestDataSourceBinding:
    """MOB and Workspace binding."""

    def _create_ds(self):
        resp = httpx.post(f"{ALB}/api/v1/data-sources", json={
            "name": f"test-bind-{uuid.uuid4().hex[:8]}",
            "source_type": "s3_prefix",
            "source_config": {"bucket": "b", "prefix": "p/"},
        }, headers=headers(), timeout=TIMEOUT)
        return resp.json()["id"]

    def test_bind_to_mob(self):
        ds_id = self._create_ds()
        mob_id = str(uuid.uuid4())

        resp = httpx.post(f"{ALB}/api/v1/data-sources/{ds_id}/mobs", json={"mob_id": mob_id},
                         headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        assert mob_id in resp.json()["mob_ids"]

        httpx.delete(f"{ALB}/api/v1/data-sources/{ds_id}", headers=headers(), timeout=TIMEOUT)

    def test_bind_to_workspace(self):
        ds_id = self._create_ds()
        ws_id = str(uuid.uuid4())

        resp = httpx.post(f"{ALB}/api/v1/data-sources/{ds_id}/workspaces", json={"workspace_id": ws_id},
                         headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        assert ws_id in resp.json()["workspace_ids"]

        httpx.delete(f"{ALB}/api/v1/data-sources/{ds_id}", headers=headers(), timeout=TIMEOUT)

    def test_unbind_from_mob(self):
        ds_id = self._create_ds()
        mob_id = str(uuid.uuid4())

        # Bind
        httpx.post(f"{ALB}/api/v1/data-sources/{ds_id}/mobs", json={"mob_id": mob_id},
                  headers=headers(), timeout=TIMEOUT)
        # Unbind
        resp = httpx.delete(f"{ALB}/api/v1/data-sources/{ds_id}/mobs/{mob_id}",
                           headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        assert mob_id not in resp.json()["mob_ids"]

        httpx.delete(f"{ALB}/api/v1/data-sources/{ds_id}", headers=headers(), timeout=TIMEOUT)

    def test_bind_idempotent(self):
        """Binding the same resource twice doesn't error."""
        ds_id = self._create_ds()
        mob_id = str(uuid.uuid4())

        httpx.post(f"{ALB}/api/v1/data-sources/{ds_id}/mobs", json={"mob_id": mob_id},
                  headers=headers(), timeout=TIMEOUT)
        resp = httpx.post(f"{ALB}/api/v1/data-sources/{ds_id}/mobs", json={"mob_id": mob_id},
                         headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        assert resp.json()["mob_ids"].count(mob_id) == 1  # Not duplicated

        httpx.delete(f"{ALB}/api/v1/data-sources/{ds_id}", headers=headers(), timeout=TIMEOUT)


class TestDataSourceSecurity:
    """RBAC enforcement on data sources."""

    def test_requires_auth(self):
        resp = httpx.get(f"{ALB}/api/v1/data-sources", timeout=TIMEOUT)
        assert resp.status_code in (401, 403)

    def test_create_requires_auth(self):
        resp = httpx.post(f"{ALB}/api/v1/data-sources", json={
            "name": "test", "source_type": "s3_prefix", "source_config": {},
        }, timeout=TIMEOUT)
        assert resp.status_code in (401, 403)
