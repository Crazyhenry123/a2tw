"""E2E tests for Demo 2: Eval Gate — pre-deploy evaluation.

Tests that the eval endpoint runs safety probes and config validation,
and that the deploy pipeline blocks on eval failure.

Requires: deployed services on ALB.
Run: ALB=http://a2tw-dev-... pytest tests/e2e/test_demo2_eval_gate.py -v
"""

import uuid

import httpx
import pytest

from tests.conftest import ALB, ADMIN_ID, TIMEOUT


def headers():
    return {"X-Dev-User-Id": ADMIN_ID}


class TestEvalGate:
    """Pre-deploy evaluation gate."""

    def test_eval_endpoint_returns_results(self):
        """POST /deployments/eval returns structured results."""
        resp = httpx.post(f"{ALB}/api/v1/deployments/eval", json={
            "workspace_id": "00000000-0000-0000-0000-000000000001",
            "proposal_id": str(uuid.uuid4()),  # Nonexistent
        }, headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        data = resp.json()
        assert "passed" in data
        assert "summary" in data
        assert "eval_run_id" in data

    def test_eval_has_safety_score(self):
        """Eval result includes safety probe results."""
        resp = httpx.post(f"{ALB}/api/v1/deployments/eval", json={
            "workspace_id": "00000000-0000-0000-0000-000000000001",
            "proposal_id": str(uuid.uuid4()),
        }, headers=headers(), timeout=TIMEOUT)
        data = resp.json()
        summary = data.get("summary", {})
        assert "safety_score" in summary
        assert "safety_probes_blocked" in summary

    def test_eval_catches_missing_proposal(self):
        """Eval correctly reports missing proposal."""
        resp = httpx.post(f"{ALB}/api/v1/deployments/eval", json={
            "workspace_id": "00000000-0000-0000-0000-000000000001",
            "proposal_id": str(uuid.uuid4()),  # Does not exist
        }, headers=headers(), timeout=TIMEOUT)
        data = resp.json()
        assert data["passed"] is False
        config_issues = data.get("summary", {}).get("config_issues", [])
        assert any("Proposal not found" in issue for issue in config_issues)

    def test_eval_catches_missing_mobs(self):
        """Eval correctly reports no MOBs assigned."""
        resp = httpx.post(f"{ALB}/api/v1/deployments/eval", json={
            "workspace_id": "00000000-0000-0000-0000-000000000001",
            "proposal_id": str(uuid.uuid4()),
        }, headers=headers(), timeout=TIMEOUT)
        data = resp.json()
        config_issues = data.get("summary", {}).get("config_issues", [])
        assert any("MOB" in issue for issue in config_issues)

    def test_eval_result_retrievable(self):
        """Eval run can be retrieved by ID."""
        resp = httpx.post(f"{ALB}/api/v1/deployments/eval", json={
            "workspace_id": "00000000-0000-0000-0000-000000000001",
            "proposal_id": str(uuid.uuid4()),
        }, headers=headers(), timeout=TIMEOUT)
        data = resp.json()
        eval_id = data.get("eval_run_id")
        assert eval_id

        # Retrieve the eval run
        resp2 = httpx.get(f"{ALB}/api/v1/deployments/eval/{eval_id}",
                         headers=headers(), timeout=TIMEOUT)
        assert resp2.status_code == 200
        result = resp2.json()
        assert result["status"] == "completed"
        assert result["summary"] is not None

    def test_eval_requires_workspace_and_proposal(self):
        """Eval endpoint rejects request without required fields."""
        resp = httpx.post(f"{ALB}/api/v1/deployments/eval", json={},
                         headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 422

    def test_eval_requires_auth(self):
        """Eval endpoint requires authentication."""
        resp = httpx.post(f"{ALB}/api/v1/deployments/eval", json={
            "workspace_id": "test", "proposal_id": "test",
        }, timeout=TIMEOUT)
        assert resp.status_code in (401, 403)
