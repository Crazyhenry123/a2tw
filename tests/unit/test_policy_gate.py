"""Unit tests for PolicyGate — layered tool-call policy evaluation."""

import pytest
from unittest.mock import AsyncMock, MagicMock, call

from services.guardrail.app.services.policy_gate import PolicyGate


def _make_mock_session(
    boundaries: dict | None = None,
    whitelist: list | None = None,
    cedar_policies: list[dict] | None = None,
    include_whitelist: bool = True,
):
    """Build an AsyncSession mock with configurable query returns.

    The PolicyGate issues up to 4 sequential execute() calls:
      1. _load_agent_boundaries  -> boundaries
      2. _load_mob_whitelist     -> whitelist (only if mob_id provided)
      3. _load_active_policies   -> cedar_policies
      4. _log_decision           -> INSERT (we don't need a return)

    Set include_whitelist=False when mob_id will be None (skips whitelist call).
    """
    call_results = []

    # 1. Agent boundaries
    r1 = MagicMock()
    if boundaries is not None:
        r1.mappings.return_value.first.return_value = {"boundaries": boundaries}
    else:
        r1.mappings.return_value.first.return_value = None
    call_results.append(r1)

    # 2. MOB whitelist (only added when mob_id will be provided)
    if include_whitelist:
        r2 = MagicMock()
        if whitelist is not None:
            r2.mappings.return_value.first.return_value = {"tool_whitelist": whitelist}
        else:
            r2.mappings.return_value.first.return_value = None
        call_results.append(r2)

    # 3. Cedar policies
    r3 = MagicMock()
    if cedar_policies:
        r3.mappings.return_value = [
            {
                "id": p.get("id", "pid-1"),
                "cedar_text": p.get("cedar_text", ""),
                "scope_level": p.get("scope_level", "agent"),
                "scope_id": p.get("scope_id"),
                "guardrail_id": p.get("guardrail_id"),
            }
            for p in cedar_policies
        ]
    else:
        r3.mappings.return_value = []
    call_results.append(r3)

    # 4. _log_decision INSERT — does not read result, just needs to not explode
    r4 = MagicMock()
    call_results.append(r4)

    mock_session = AsyncMock()
    mock_session.execute = AsyncMock(side_effect=call_results)
    mock_session.commit = AsyncMock()
    return mock_session


class TestPolicyGateProhibited:

    @pytest.mark.asyncio
    async def test_prohibited_action_denied(self):
        """Tool in prohibited_actions -> DENY."""
        session = _make_mock_session(
            boundaries={"prohibited_actions": ["delete_db", "drop_table"]},
            include_whitelist=False,
        )
        gate = PolicyGate()

        result = await gate.evaluate_tool_call(
            session=session,
            agent_id="agent-1",
            session_id="sess-1",
            mob_id=None,
            tool_name="delete_db",
        )

        assert result["decision"] == "DENY"
        assert "prohibited" in result["reason"].lower()


class TestPolicyGateWhitelist:

    @pytest.mark.asyncio
    async def test_tool_not_in_whitelist_denied(self):
        """Tool not in a non-empty MOB whitelist -> DENY."""
        session = _make_mock_session(
            boundaries={},
            whitelist=["read_file", "write_file"],
        )
        gate = PolicyGate()

        result = await gate.evaluate_tool_call(
            session=session,
            agent_id="agent-1",
            session_id="sess-1",
            mob_id="mob-1",
            tool_name="execute_shell",
        )

        assert result["decision"] == "DENY"
        assert "whitelist" in result["reason"].lower()


class TestPolicyGateAllLayersPass:

    @pytest.mark.asyncio
    async def test_tool_allowed_by_all_layers(self):
        """Tool passes boundaries, whitelist, and no Cedar forbid -> ALLOW."""
        session = _make_mock_session(
            boundaries={"prohibited_actions": ["delete_db"]},
            whitelist=["read_file", "write_file"],
            cedar_policies=[],
        )
        gate = PolicyGate()

        result = await gate.evaluate_tool_call(
            session=session,
            agent_id="agent-1",
            session_id="sess-1",
            mob_id="mob-1",
            tool_name="read_file",
        )

        assert result["decision"] == "ALLOW"
        assert result["reason"] is None


class TestPolicyGateDecisionLogged:

    @pytest.mark.asyncio
    async def test_decision_logged_to_db(self):
        """Every evaluation writes to tool_call_decisions via INSERT."""
        session = _make_mock_session(boundaries={}, include_whitelist=False)
        gate = PolicyGate()

        result = await gate.evaluate_tool_call(
            session=session,
            agent_id="agent-1",
            session_id="sess-1",
            mob_id=None,
            tool_name="read_file",
        )

        # The _log_decision method should have issued an execute() call.
        # With no mob_id, there are 3 execute calls: boundaries, cedar, INSERT
        # (whitelist is skipped when mob_id is None)
        assert result["decision_id"]  # a UUID string was returned

        # Verify session.execute was called (at least the INSERT call)
        assert session.execute.call_count >= 3
        # Verify commit was called (for the INSERT)
        assert session.commit.await_count >= 1


class TestPolicyGateCedarPolicy:

    @pytest.mark.asyncio
    async def test_cedar_forbid_matching_tool_denied(self):
        """Cedar policy with forbid block containing the tool name -> DENY."""
        cedar_text = (
            'forbid(principal, action == Action::"invoke_tool", resource)\n'
            '  when { resource.toolName in ["dangerous_tool"] };'
        )
        session = _make_mock_session(
            boundaries={},
            cedar_policies=[{"id": "cp-1", "cedar_text": cedar_text}],
            include_whitelist=False,
        )
        gate = PolicyGate()

        result = await gate.evaluate_tool_call(
            session=session,
            agent_id="agent-1",
            session_id="sess-1",
            mob_id=None,
            tool_name="dangerous_tool",
        )

        assert result["decision"] == "DENY"
        assert "cp-1" in result["policy_ids"]
        assert "Cedar" in result["reason"]


class TestPolicyGateEmptyConfig:

    @pytest.mark.asyncio
    async def test_empty_boundaries_and_no_policies_allows(self):
        """No boundaries, empty whitelist, no Cedar policies -> ALLOW."""
        session = _make_mock_session(
            boundaries={},
            cedar_policies=[],
            include_whitelist=False,
        )
        gate = PolicyGate()

        result = await gate.evaluate_tool_call(
            session=session,
            agent_id="agent-1",
            session_id="sess-1",
            mob_id=None,
            tool_name="any_tool",
        )

        assert result["decision"] == "ALLOW"
