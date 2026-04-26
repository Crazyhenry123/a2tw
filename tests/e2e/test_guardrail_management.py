"""E2E tests for comprehensive guardrail management with Bedrock policy mapping.

Tests CRUD with structured Bedrock policies, detail page fields,
sync status, and role-based access (admin vs user).

Requires: deployed services on ALB.
Run: ALB=http://a2tw-dev-... pytest tests/e2e/test_guardrail_management.py -v
"""

import uuid

import httpx
import pytest

from tests.conftest import ALB, ADMIN_ID, TIMEOUT


def admin():
    return {"X-Dev-User-Id": ADMIN_ID}


class TestGuardrailCRUDWithPolicies:
    """Create guardrails with structured Bedrock policy configs."""

    def test_create_with_content_filters(self):
        resp = httpx.post(f"{ALB}/api/v1/guardrails", json={
            "name": f"test-cf-{uuid.uuid4().hex[:8]}",
            "scope_type": "input",
            "description": "Content filter test",
            "content_filters": [
                {"type": "HATE", "input_strength": "HIGH", "output_strength": "MEDIUM"},
                {"type": "VIOLENCE", "input_strength": "MEDIUM", "output_strength": "LOW"},
            ],
        }, headers=admin(), timeout=TIMEOUT)
        assert resp.status_code == 201
        g = resp.json()
        assert g["content_filters"] is not None
        assert len(g["content_filters"]) == 2
        assert g["content_filters"][0]["type"] == "HATE"
        assert g["content_filters"][0]["input_strength"] == "HIGH"
        assert g["description"] == "Content filter test"
        # Cleanup
        httpx.delete(f"{ALB}/api/v1/guardrails/{g['id']}", headers=admin(), timeout=TIMEOUT)

    def test_create_with_denied_topics(self):
        resp = httpx.post(f"{ALB}/api/v1/guardrails", json={
            "name": f"test-dt-{uuid.uuid4().hex[:8]}",
            "scope_type": "output",
            "denied_topics": [
                {"name": "financial_advice", "definition": "Investment recommendations", "examples": ["Buy AAPL"]},
                {"name": "medical_advice", "definition": "Health diagnoses", "examples": []},
            ],
        }, headers=admin(), timeout=TIMEOUT)
        assert resp.status_code == 201
        g = resp.json()
        assert g["denied_topics"] is not None
        assert len(g["denied_topics"]) == 2
        assert g["denied_topics"][0]["name"] == "financial_advice"
        httpx.delete(f"{ALB}/api/v1/guardrails/{g['id']}", headers=admin(), timeout=TIMEOUT)

    def test_create_with_pii_entities(self):
        resp = httpx.post(f"{ALB}/api/v1/guardrails", json={
            "name": f"test-pii-{uuid.uuid4().hex[:8]}",
            "scope_type": "input",
            "sensitive_info_filters": {
                "pii_entities": [
                    {"type": "EMAIL", "action": "ANONYMIZE"},
                    {"type": "US_SOCIAL_SECURITY_NUMBER", "action": "BLOCK"},
                    {"type": "CREDIT_DEBIT_CARD_NUMBER", "action": "BLOCK"},
                ],
                "regex_patterns": [],
            },
        }, headers=admin(), timeout=TIMEOUT)
        assert resp.status_code == 201
        g = resp.json()
        assert g["sensitive_info_filters"] is not None
        assert len(g["sensitive_info_filters"]["pii_entities"]) == 3
        httpx.delete(f"{ALB}/api/v1/guardrails/{g['id']}", headers=admin(), timeout=TIMEOUT)

    def test_create_with_contextual_grounding(self):
        resp = httpx.post(f"{ALB}/api/v1/guardrails", json={
            "name": f"test-cg-{uuid.uuid4().hex[:8]}",
            "scope_type": "output",
            "contextual_grounding": {
                "grounding_threshold": 0.8,
                "relevance_threshold": 0.9,
            },
        }, headers=admin(), timeout=TIMEOUT)
        assert resp.status_code == 201
        g = resp.json()
        assert g["contextual_grounding"] is not None
        assert g["contextual_grounding"]["grounding_threshold"] == 0.8
        httpx.delete(f"{ALB}/api/v1/guardrails/{g['id']}", headers=admin(), timeout=TIMEOUT)

    def test_create_with_word_filters(self):
        resp = httpx.post(f"{ALB}/api/v1/guardrails", json={
            "name": f"test-wf-{uuid.uuid4().hex[:8]}",
            "scope_type": "input",
            "word_filters": {
                "managed_word_lists": ["PROFANITY"],
                "custom_words": ["competitor_name", "internal_project"],
            },
        }, headers=admin(), timeout=TIMEOUT)
        assert resp.status_code == 201
        g = resp.json()
        assert g["word_filters"] is not None
        assert "PROFANITY" in g["word_filters"]["managed_word_lists"]
        httpx.delete(f"{ALB}/api/v1/guardrails/{g['id']}", headers=admin(), timeout=TIMEOUT)

    def test_create_with_all_policies(self):
        """Create a guardrail with every Bedrock policy type configured."""
        resp = httpx.post(f"{ALB}/api/v1/guardrails", json={
            "name": f"test-full-{uuid.uuid4().hex[:8]}",
            "scope_type": "input",
            "is_mandatory": True,
            "description": "Full policy guardrail",
            "content_filters": [{"type": "HATE", "input_strength": "HIGH", "output_strength": "HIGH"}],
            "denied_topics": [{"name": "politics", "definition": "Political discussion", "examples": []}],
            "word_filters": {"managed_word_lists": ["PROFANITY"], "custom_words": []},
            "sensitive_info_filters": {"pii_entities": [{"type": "EMAIL", "action": "ANONYMIZE"}], "regex_patterns": []},
            "contextual_grounding": {"grounding_threshold": 0.7, "relevance_threshold": 0.7},
        }, headers=admin(), timeout=TIMEOUT)
        assert resp.status_code == 201
        g = resp.json()
        assert g["content_filters"] is not None
        assert g["denied_topics"] is not None
        assert g["word_filters"] is not None
        assert g["sensitive_info_filters"] is not None
        assert g["contextual_grounding"] is not None
        assert g["is_mandatory"] is True
        assert g["description"] == "Full policy guardrail"
        httpx.delete(f"{ALB}/api/v1/guardrails/{g['id']}", headers=admin(), timeout=TIMEOUT)


class TestGuardrailUpdate:
    """Update guardrails with structured policies."""

    def test_update_adds_content_filters(self):
        # Create bare guardrail
        resp = httpx.post(f"{ALB}/api/v1/guardrails", json={
            "name": f"test-upd-{uuid.uuid4().hex[:8]}",
            "scope_type": "input",
        }, headers=admin(), timeout=TIMEOUT)
        gid = resp.json()["id"]

        # Update to add content filters
        resp = httpx.patch(f"{ALB}/api/v1/guardrails/{gid}", json={
            "content_filters": [{"type": "HATE", "input_strength": "HIGH", "output_strength": "HIGH"}],
            "description": "Updated with content filters",
        }, headers=admin(), timeout=TIMEOUT)
        assert resp.status_code == 200
        g = resp.json()
        assert g["content_filters"] is not None
        assert g["description"] == "Updated with content filters"
        httpx.delete(f"{ALB}/api/v1/guardrails/{gid}", headers=admin(), timeout=TIMEOUT)


class TestGuardrailListWithPolicies:
    """List guardrails shows policy badges and sync status."""

    def test_list_includes_structured_fields(self):
        resp = httpx.get(f"{ALB}/api/v1/guardrails", headers=admin(), timeout=TIMEOUT)
        assert resp.status_code == 200
        items = resp.json()
        assert isinstance(items, list)
        if items:
            g = items[0]
            # All guardrails should have these fields (may be None)
            assert "content_filters" in g
            assert "denied_topics" in g
            assert "sensitive_info_filters" in g
            assert "bedrock_guardrail_id" in g
            assert "sync_status" in g

    def test_list_includes_description(self):
        resp = httpx.get(f"{ALB}/api/v1/guardrails", headers=admin(), timeout=TIMEOUT)
        items = resp.json()
        for g in items[:5]:
            assert "description" in g


class TestGuardrailDetailGet:
    """Get single guardrail returns full detail with Bedrock mapping."""

    def test_get_returns_all_fields(self):
        # Create with policies
        resp = httpx.post(f"{ALB}/api/v1/guardrails", json={
            "name": f"test-detail-{uuid.uuid4().hex[:8]}",
            "scope_type": "input",
            "content_filters": [{"type": "VIOLENCE", "input_strength": "LOW", "output_strength": "NONE"}],
            "description": "Detail test",
        }, headers=admin(), timeout=TIMEOUT)
        gid = resp.json()["id"]

        # Get detail
        resp = httpx.get(f"{ALB}/api/v1/guardrails/{gid}", headers=admin(), timeout=TIMEOUT)
        assert resp.status_code == 200
        g = resp.json()
        assert g["id"] == gid
        assert g["description"] == "Detail test"
        assert g["content_filters"][0]["type"] == "VIOLENCE"
        assert g["bedrock_guardrail_id"] is None
        assert g["sync_status"] is None
        httpx.delete(f"{ALB}/api/v1/guardrails/{gid}", headers=admin(), timeout=TIMEOUT)


class TestBedrockSync:
    """Sync to Bedrock endpoint."""

    def test_sync_requires_admin(self):
        """Non-admin users can't sync to Bedrock."""
        # Create a fresh user
        tag = f"test-{uuid.uuid4().hex[:8]}"
        login_resp = httpx.post(f"{ALB}/api/v1/auth/dev-login", json={
            "email": f"{tag}@test.com", "display_name": "Test",
            "department": "Engineering", "job_title": "Tester",
        }, timeout=TIMEOUT)
        if login_resp.status_code == 200:
            uid = login_resp.json().get("user_id", "")
            resp = httpx.post(f"{ALB}/api/v1/guardrails-meta/sync/{uuid.uuid4()}",
                             headers={"X-Dev-User-Id": uid}, timeout=TIMEOUT)
            assert resp.status_code == 403

    def test_sync_nonexistent_guardrail(self):
        resp = httpx.post(f"{ALB}/api/v1/guardrails-meta/sync/{uuid.uuid4()}",
                         headers=admin(), timeout=TIMEOUT)
        # Should be 404 or 500 (guardrail not found)
        assert resp.status_code in (404, 500)


class TestMandatoryGuardrails:
    """Mandatory guardrails returned with full policy detail."""

    def test_mandatory_have_structured_fields(self):
        resp = httpx.get(f"{ALB}/api/v1/guardrails-meta/mandatory", headers=admin(), timeout=TIMEOUT)
        assert resp.status_code == 200
        items = resp.json()
        for g in items:
            assert g["is_mandatory"] is True
            assert "content_filters" in g
            assert "bedrock_guardrail_id" in g
            assert "sync_status" in g
