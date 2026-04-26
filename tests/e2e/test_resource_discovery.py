"""E2E tests for Resource Discovery — scan, categories, filtering.

Requires: deployed services on ALB with ECS task role having discovery permissions.
Run: ALB=http://a2tw-dev-... pytest tests/e2e/test_resource_discovery.py -v
"""

import httpx
import pytest

from tests.conftest import ALB, ADMIN_ID, TIMEOUT


def headers():
    return {"X-Dev-User-Id": ADMIN_ID}


class TestResourceScan:
    """Resource discovery scan and listing."""

    def test_scan_returns_count(self):
        """POST /resources/scan returns completed status with resource count."""
        resp = httpx.post(f"{ALB}/api/v1/resources/scan", headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 202
        data = resp.json()
        assert data["status"] == "completed"
        assert "resource_count" in data
        assert data["resource_count"] >= 0

    def test_resources_list(self):
        """GET /resources returns a list of discovered resources."""
        resp = httpx.get(f"{ALB}/api/v1/resources", headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        data = resp.json()
        assert "resources" in data
        assert isinstance(data["resources"], list)

    def test_resources_have_required_fields(self):
        """Each resource has the expected structure."""
        resp = httpx.get(f"{ALB}/api/v1/resources", headers=headers(), timeout=TIMEOUT)
        resources = resp.json().get("resources", [])
        if not resources:
            pytest.skip("No resources discovered — scan first")

        required = ["resource_type", "category", "name", "arn", "region", "summary"]
        for r in resources[:5]:
            for field in required:
                assert field in r, f"Resource {r.get('name', '?')} missing field: {field}"

    def test_resources_have_categories(self):
        """Resources have proper category and subcategory."""
        resp = httpx.get(f"{ALB}/api/v1/resources", headers=headers(), timeout=TIMEOUT)
        resources = resp.json().get("resources", [])
        if not resources:
            pytest.skip("No resources discovered")

        valid_categories = {"LLM", "Knowledge", "AI Agent", "Database", "Storage",
                           "Compute", "Security", "Messaging"}
        for r in resources[:10]:
            assert r["category"] in valid_categories, f"{r['name']} has invalid category: {r['category']}"

    def test_filter_by_category(self):
        """GET /resources?category=Storage returns only storage resources."""
        resp = httpx.get(f"{ALB}/api/v1/resources", params={"category": "Storage"},
                        headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        resources = resp.json().get("resources", [])
        for r in resources:
            assert r["category"] == "Storage"

    def test_filter_by_compute(self):
        """GET /resources?category=Compute returns Lambda, ECS, EC2."""
        resp = httpx.get(f"{ALB}/api/v1/resources", params={"category": "Compute"},
                        headers=headers(), timeout=TIMEOUT)
        resources = resp.json().get("resources", [])
        valid_types = {"lambda_function", "ec2_instance", "ecs_cluster", "ecs_service"}
        for r in resources:
            assert r["resource_type"] in valid_types


class TestBedrockModels:
    """Bedrock model catalog."""

    def test_list_models_static(self):
        """Static fallback returns 3+ models."""
        resp = httpx.get(f"{ALB}/api/v1/resources/bedrock-models", params={"live": "false"},
                        headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        models = resp.json()["models"]
        assert len(models) >= 3

    def test_list_models_live(self):
        """Live endpoint returns models."""
        resp = httpx.get(f"{ALB}/api/v1/resources/bedrock-models", params={"live": "true"},
                        headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        assert len(resp.json()["models"]) >= 3

    def test_model_capabilities(self):
        """Model capabilities endpoint returns expected fields."""
        resp = httpx.get(f"{ALB}/api/v1/resources/bedrock-models/anthropic.claude-sonnet-4-6-v1/capabilities",
                        headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        caps = resp.json()
        assert caps["supports_tools"] is True
        assert caps["supports_vision"] is True

    def test_nonexistent_model_404(self):
        resp = httpx.get(f"{ALB}/api/v1/resources/bedrock-models/fake-model/capabilities",
                        headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 404

    def test_requires_auth(self):
        resp = httpx.get(f"{ALB}/api/v1/resources/bedrock-models", timeout=TIMEOUT)
        assert resp.status_code in (401, 403)
