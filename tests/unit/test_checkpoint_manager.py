"""Unit tests for CheckpointManager — create, prune, auto-checkpoint, build_agent_state."""

import hashlib
import json

import pytest
from unittest.mock import AsyncMock, MagicMock

from services.system_generator.app.services.checkpoint_manager import CheckpointManager


def _make_mock_session():
    """Basic mock session with execute and commit."""
    session = AsyncMock()
    session.execute = AsyncMock()
    session.commit = AsyncMock()
    return session


class TestCreateCheckpoint:

    @pytest.mark.asyncio
    async def test_create_checkpoint_inserts_correctly(self):
        """create_checkpoint issues INSERT and returns a UUID checkpoint_id."""
        session = _make_mock_session()
        mgr = CheckpointManager()

        agent_state = {"messages": [{"role": "user", "content": "hello"}]}
        tool_results = {"search": {"status": "ok"}}

        checkpoint_id = await mgr.create_checkpoint(
            session=session,
            session_id="sess-1",
            step_number=5,
            agent_state=agent_state,
            tool_results=tool_results,
            is_rollback_point=True,
        )

        assert checkpoint_id  # non-empty UUID string
        assert len(checkpoint_id) == 36  # UUID format

        # Verify execute was called with INSERT
        session.execute.assert_awaited_once()
        call_args = session.execute.call_args
        sql_text = str(call_args[0][0])
        assert "INSERT" in sql_text

        # Verify the params
        params = call_args[0][1]
        assert params["sid"] == "sess-1"
        assert params["step"] == 5
        assert params["rollback"] is True
        assert json.loads(params["state"]) == agent_state

        session.commit.assert_awaited_once()


class TestShouldAutoCheckpoint:

    @pytest.mark.asyncio
    async def test_auto_checkpoint_at_interval_multiples(self):
        """should_auto_checkpoint returns True at step multiples of the interval."""
        mgr = CheckpointManager()

        assert await mgr.should_auto_checkpoint(5, interval=5) is True
        assert await mgr.should_auto_checkpoint(10, interval=5) is True
        assert await mgr.should_auto_checkpoint(15, interval=5) is True

    @pytest.mark.asyncio
    async def test_auto_checkpoint_false_otherwise(self):
        """should_auto_checkpoint returns False for non-multiples and step 0."""
        mgr = CheckpointManager()

        assert await mgr.should_auto_checkpoint(0, interval=5) is False
        assert await mgr.should_auto_checkpoint(1, interval=5) is False
        assert await mgr.should_auto_checkpoint(3, interval=5) is False
        assert await mgr.should_auto_checkpoint(7, interval=5) is False


class TestBuildAgentState:

    @pytest.mark.asyncio
    async def test_build_agent_state_returns_correct_structure(self):
        """build_agent_state returns messages, model_id, system_prompt_hash, tool_context."""
        session = _make_mock_session()

        messages = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}]
        r_select = MagicMock()
        r_select.mappings.return_value.first.return_value = {"messages": messages}
        session.execute = AsyncMock(return_value=r_select)

        mgr = CheckpointManager()
        system_prompt = "You are a helpful assistant."
        state = await mgr.build_agent_state(
            session=session,
            session_id="sess-1",
            model_id="claude-3-sonnet",
            system_prompt=system_prompt,
            tool_context={"tools": ["search"]},
        )

        assert state["messages"] == messages
        assert state["model_id"] == "claude-3-sonnet"
        assert state["system_prompt_hash"] == hashlib.sha256(system_prompt.encode()).hexdigest()
        assert state["tool_context"] == {"tools": ["search"]}
        assert "checkpoint_created_at" in state["step_metadata"]


class TestPruneCheckpoints:

    @pytest.mark.asyncio
    async def test_prune_deletes_old_non_rollback_checkpoints(self):
        """prune_checkpoints finds the cutoff and deletes old non-rollback checkpoints."""
        session = _make_mock_session()

        # First call: SELECT step_number ... LIMIT 1 OFFSET N-1 (find cutoff)
        r_cutoff = MagicMock()
        r_cutoff.mappings.return_value.first.return_value = {"step_number": 10}

        # Second call: DELETE ... WHERE step_number < cutoff AND is_rollback_point = FALSE
        r_delete = MagicMock()
        r_delete.rowcount = 3

        session.execute = AsyncMock(side_effect=[r_cutoff, r_delete])

        mgr = CheckpointManager()
        deleted = await mgr.prune_checkpoints(session, session_id="sess-1", keep_last_n=5)

        assert deleted == 3
        assert session.execute.call_count == 2
        session.commit.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_prune_noop_when_fewer_than_keep(self):
        """prune_checkpoints returns 0 when fewer checkpoints exist than keep_last_n."""
        session = _make_mock_session()

        r_cutoff = MagicMock()
        r_cutoff.mappings.return_value.first.return_value = None  # no row found

        session.execute = AsyncMock(return_value=r_cutoff)

        mgr = CheckpointManager()
        deleted = await mgr.prune_checkpoints(session, session_id="sess-1", keep_last_n=5)

        assert deleted == 0
