"""E2E tests for Demo 3: Cost Budget — token tracking and enforcement.

Tests that session budgets are initialized, token usage is tracked,
and budget can be extended.

Requires: deployed services on ALB.
Run: ALB=http://a2tw-dev-... pytest tests/e2e/test_demo3_cost_budget.py -v
"""

import httpx
import pytest

from tests.conftest import ALB, ADMIN_ID, TIMEOUT


def headers():
    return {"X-Dev-User-Id": ADMIN_ID}


WS_ID = "00000000-0000-0000-0000-000000000001"


class TestCostBudget:
    """Token budget tracking per session."""

    def _create_session(self):
        resp = httpx.post(f"{ALB}/api/v1/sessions", json={"workspace_id": WS_ID},
                         headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 201
        return resp.json()["id"]

    def test_budget_initialized_on_session_create(self):
        """New session has a budget with default values."""
        sid = self._create_session()
        resp = httpx.get(f"{ALB}/api/v1/sessions/{sid}/budget",
                        headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        budget = resp.json()
        assert budget["token_budget"] == 50000
        assert budget["token_spent"] == 0
        assert budget["budget_remaining"] == 50000
        assert budget["status"] == "active"
        assert budget["budget_exceeded"] is False

    def test_budget_has_all_fields(self):
        """Budget response includes all expected fields."""
        sid = self._create_session()
        resp = httpx.get(f"{ALB}/api/v1/sessions/{sid}/budget",
                        headers=headers(), timeout=TIMEOUT)
        budget = resp.json()
        required_fields = ["token_budget", "token_spent", "budget_remaining",
                          "steps_taken", "max_steps", "status", "budget_exceeded"]
        for field in required_fields:
            assert field in budget, f"Missing field: {field}"

    def test_budget_extend(self):
        """Budget can be extended with additional tokens."""
        sid = self._create_session()

        # Extend by 10000 tokens
        resp = httpx.post(f"{ALB}/api/v1/sessions/{sid}/budget/extend", json={
            "additional_tokens": 10000,
        }, headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 200
        result = resp.json()
        assert result["token_budget"] == 60000  # 50000 + 10000
        assert result["status"] == "active"

    def test_budget_extend_nonexistent_session(self):
        """Extending budget for nonexistent session returns 404."""
        resp = httpx.post(f"{ALB}/api/v1/sessions/nonexistent-id/budget/extend", json={
            "additional_tokens": 5000,
        }, headers=headers(), timeout=TIMEOUT)
        assert resp.status_code == 404

    def test_budget_endpoint_requires_auth(self):
        """Budget endpoint requires authentication."""
        resp = httpx.get(f"{ALB}/api/v1/sessions/some-id/budget", timeout=TIMEOUT)
        assert resp.status_code in (401, 403)
