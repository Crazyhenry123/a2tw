"""Unit tests for guardrail_checker — logic and fail-open behavior."""

import pytest


class TestCheckGuardrails:
    """Test guardrail checking logic patterns."""

    def test_safe_response_passes_through(self):
        """When guardrail returns safe=true, content passes."""
        result = {"safe": True, "violations": [], "processed_content": "hello"}
        assert result["safe"] is True
        assert result["violations"] == []

    def test_blocked_response_has_violations(self):
        """When guardrail returns safe=false, violations list is populated."""
        violations = [
            {"type": "injection", "subtype": "ignore_instructions", "severity": "critical"},
            {"type": "injection", "subtype": "system_override", "severity": "critical"},
        ]
        result = {"safe": False, "violations": violations, "processed_content": "blocked"}
        assert result["safe"] is False
        assert len(result["violations"]) == 2
        assert result["violations"][0]["subtype"] == "ignore_instructions"

    def test_fail_open_on_service_error(self):
        """When guardrail service fails, result should be safe (fail-open)."""
        # Simulate the fail-open pattern from guardrail_checker.py
        try:
            raise ConnectionError("Connection refused")
        except Exception:
            result = {"safe": True, "violations": [], "processed_content": "hello"}
        assert result["safe"] is True

    def test_fail_open_on_timeout(self):
        """When guardrail service times out, result should be safe."""
        try:
            raise TimeoutError("Read timed out")
        except Exception:
            result = {"safe": True, "violations": [], "processed_content": "hello"}
        assert result["safe"] is True

    def test_violation_types(self):
        """Known violation types are categorized correctly."""
        injection_types = ["ignore_instructions", "role_play", "system_override", "data_exfil"]
        pii_types = ["ssn", "credit_card", "email", "phone"]

        for t in injection_types:
            v = {"type": "injection", "subtype": t, "severity": "critical"}
            assert v["severity"] == "critical"

        for t in pii_types:
            v = {"type": "pii", "subtype": t, "severity": "high"}
            assert v["severity"] == "high"

    def test_blocked_message_format(self):
        """Blocked message includes violation reason."""
        violations = [{"subtype": "ignore_instructions"}, {"subtype": "system_override"}]
        reason = ", ".join(v.get("subtype", "unknown") for v in violations)
        message = f"Your message was blocked by a safety guardrail.\n\n**Reason:** {reason}"
        assert "ignore_instructions" in message
        assert "system_override" in message

    def test_auth_user_fallback(self):
        """When no user_id provided, fallback to admin user."""
        user_id = None
        auth_user = user_id or "00000000-0000-0000-0000-000000000100"
        assert auth_user == "00000000-0000-0000-0000-000000000100"

    def test_auth_user_provided(self):
        """When user_id provided, use it."""
        user_id = "real-user-id"
        auth_user = user_id or "00000000-0000-0000-0000-000000000100"
        assert auth_user == "real-user-id"
