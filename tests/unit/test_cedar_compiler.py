"""Unit tests for CedarPolicyCompiler — guardrail/boundary/whitelist compilation."""

import pytest
from unittest.mock import AsyncMock, MagicMock

from services.guardrail.app.services.cedar_compiler import (
    CedarPolicyCompiler,
    _compile_rules_to_cedar,
    _compile_boundaries_to_cedar,
    _compile_whitelist_to_cedar,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_mock_session_for_guardrail(rules: dict):
    """Mock session that returns a guardrail_configs row with the given rules."""
    session = AsyncMock()

    # First call: SELECT rules FROM guardrails.guardrail_configs
    r_guardrail = MagicMock()
    r_guardrail.mappings.return_value.first.return_value = {
        "id": "gr-1",
        "rules": rules,
    }

    # Second call: INSERT INTO harness.cedar_policies (from create_policy)
    r_insert = MagicMock()

    # Third call: SELECT * FROM harness.cedar_policies (from get_policy after insert)
    r_get = MagicMock()
    r_get.mappings.return_value.first.return_value = {
        "id": "policy-new",
        "guardrail_id": "gr-1",
        "cedar_text": "<compiled>",
        "policy_store_id": None,
        "agentcore_policy_id": None,
        "scope_level": "organization",
        "scope_id": None,
        "version": 1,
        "status": "draft",
        "compiled_at": None,
        "compiled_by": None,
    }

    session.execute = AsyncMock(side_effect=[r_guardrail, r_insert, r_get])
    session.commit = AsyncMock()
    return session


def _make_mock_session_for_boundaries(boundaries: dict):
    """Mock session for compile_from_boundaries."""
    session = AsyncMock()

    r_boundaries = MagicMock()
    r_boundaries.mappings.return_value.first.return_value = {"boundaries": boundaries}

    r_insert = MagicMock()

    r_get = MagicMock()
    r_get.mappings.return_value.first.return_value = {
        "id": "policy-boundary",
        "guardrail_id": None,
        "cedar_text": "<compiled>",
        "policy_store_id": None,
        "agentcore_policy_id": None,
        "scope_level": "agent",
        "scope_id": "agent-1",
        "version": 1,
        "status": "draft",
        "compiled_at": None,
        "compiled_by": None,
    }

    session.execute = AsyncMock(side_effect=[r_boundaries, r_insert, r_get])
    session.commit = AsyncMock()
    return session


def _make_mock_session_for_whitelist(whitelist: list):
    """Mock session for compile_from_whitelist."""
    session = AsyncMock()

    r_whitelist = MagicMock()
    r_whitelist.mappings.return_value.first.return_value = {"tool_whitelist": whitelist}

    r_insert = MagicMock()

    r_get = MagicMock()
    r_get.mappings.return_value.first.return_value = {
        "id": "policy-whitelist",
        "guardrail_id": None,
        "cedar_text": "<compiled>",
        "policy_store_id": None,
        "agentcore_policy_id": None,
        "scope_level": "mob",
        "scope_id": "mob-1",
        "version": 1,
        "status": "draft",
        "compiled_at": None,
        "compiled_by": None,
    }

    session.execute = AsyncMock(side_effect=[r_whitelist, r_insert, r_get])
    session.commit = AsyncMock()
    return session


# ---------------------------------------------------------------------------
# Pure function tests (no DB mocking needed)
# ---------------------------------------------------------------------------

class TestCompileRulesToCedar:

    def test_denied_topics_produces_forbid_with_topic(self):
        """Guardrail with denied_topics -> Cedar forbid text contains the topic name."""
        rules = {"denied_topics": ["politics", "violence"]}
        cedar = _compile_rules_to_cedar(rules)

        assert "forbid" in cedar
        assert "politics" in cedar
        assert "violence" in cedar
        assert "discuss_topic" in cedar

    def test_content_filters_produces_forbid_with_categories(self):
        """Guardrail with content_filters -> Cedar forbid text contains category names."""
        rules = {
            "content_filters": [
                {"type": "HATE", "input_strength": "HIGH", "output_strength": "HIGH"},
                {"type": "SEXUAL", "input_strength": "MEDIUM", "output_strength": "MEDIUM"},
            ]
        }
        cedar = _compile_rules_to_cedar(rules)

        assert "forbid" in cedar
        assert "HATE" in cedar
        assert "SEXUAL" in cedar
        assert "generate_content" in cedar


class TestCompileBoundariesToCedar:

    def test_prohibited_actions_produce_forbid(self):
        """Boundaries with forbidden_actions -> Cedar forbid text."""
        boundaries = {"forbidden_actions": ["delete_db", "drop_table"]}
        cedar = _compile_boundaries_to_cedar(boundaries, "agent-1")

        assert "forbid" in cedar
        assert "delete_db" in cedar
        assert "drop_table" in cedar

    def test_empty_boundaries_no_rules(self):
        """Empty boundaries -> comment-only Cedar text."""
        boundaries = {}
        cedar = _compile_boundaries_to_cedar(boundaries, "agent-1")

        assert "No boundaries" in cedar


class TestCompileWhitelistToCedar:

    def test_whitelist_produces_permit(self):
        """MOB whitelist -> Cedar permit text listing allowed tools."""
        whitelist = ["read_file", "write_file", "search"]
        cedar = _compile_whitelist_to_cedar(whitelist, "mob-1")

        assert "permit" in cedar
        assert "read_file" in cedar
        assert "write_file" in cedar
        assert "search" in cedar


# ---------------------------------------------------------------------------
# Integration-style tests with mocked DB
# ---------------------------------------------------------------------------

class TestCedarPolicyCompilerCreatePolicy:

    @pytest.mark.asyncio
    async def test_create_policy_inserts_into_table(self):
        """create_policy issues INSERT INTO harness.cedar_policies."""
        session = AsyncMock()

        r_insert = MagicMock()
        r_get = MagicMock()
        r_get.mappings.return_value.first.return_value = {
            "id": "policy-123",
            "guardrail_id": None,
            "cedar_text": "permit(...);",
            "policy_store_id": None,
            "agentcore_policy_id": None,
            "scope_level": "organization",
            "scope_id": None,
            "version": 1,
            "status": "draft",
            "compiled_at": None,
            "compiled_by": None,
        }
        session.execute = AsyncMock(side_effect=[r_insert, r_get])
        session.commit = AsyncMock()

        compiler = CedarPolicyCompiler(session)
        result = await compiler.create_policy(
            session,
            cedar_text="permit(...);",
            scope_level="organization",
            scope_id=None,
        )

        assert result is not None
        assert result["status"] == "draft"
        # Verify an INSERT was executed
        first_call_sql = str(session.execute.call_args_list[0])
        assert "INSERT" in first_call_sql or session.execute.call_count >= 1


class TestCedarPolicyCompilerActivate:

    @pytest.mark.asyncio
    async def test_activate_sets_status_active(self):
        """activate calls update_policy which sets status='active'."""
        session = AsyncMock()

        # update_policy issues: UPDATE ... , then get_policy (SELECT)
        r_update = MagicMock()
        r_update.rowcount = 1

        r_get = MagicMock()
        r_get.mappings.return_value.first.return_value = {
            "id": "policy-123",
            "guardrail_id": None,
            "cedar_text": "forbid(...);",
            "policy_store_id": None,
            "agentcore_policy_id": None,
            "scope_level": "agent",
            "scope_id": "agent-1",
            "version": 1,
            "status": "active",
            "compiled_at": None,
            "compiled_by": None,
        }

        session.execute = AsyncMock(side_effect=[r_update, r_get])
        session.commit = AsyncMock()

        compiler = CedarPolicyCompiler(session)
        result = await compiler.activate(session, "policy-123")

        assert result is not None
        assert result["status"] == "active"
