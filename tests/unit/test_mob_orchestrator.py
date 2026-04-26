"""Unit tests for MOBOrchestrator — serial, parallel, supervisor topologies."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from services.core_domain.app.services.mob_orchestrator import MOBOrchestrator


def _make_mob_row(topology_type="serial_pipeline"):
    return {
        "id": "mob-1",
        "name": "Test MOB",
        "topology_type": topology_type,
        "topology_config": None,
        "status": "active",
    }


def _make_members(*roles_and_names):
    """Build member dicts. Each arg is (role, name) or just name."""
    members = []
    for i, item in enumerate(roles_and_names):
        if isinstance(item, tuple):
            role, name = item
        else:
            role, name = "executor", item
        members.append({
            "agent_id": f"agent-{i+1}",
            "role_in_mob": role,
            "execution_order": i + 1,
            "name": name,
            "model_id": "claude-3-sonnet",
            "system_prompt": "You are helpful.",
        })
    return members


def _make_harness_row():
    return {
        "output_validation_rules": {},
        "retry_strategy": {"max_retries": 1},
        "human_review_trigger": None,
        "max_consecutive_errors": 5,
        "escalation_strategy": None,
        "communication_format": "json",
        "deadlock_timeout_ms": 60000,
    }


def _setup_orchestrator(
    mob_row=None,
    members=None,
    harness_row=None,
):
    """Build an MOBOrchestrator with a mocked session.

    The session mock handles the pattern:
      1. _load_mob SELECT
      2. _load_members SELECT
      3. _load_harness SELECT
      4+ step/execution INSERT/UPDATE calls (auto-succeed)
    """
    session = AsyncMock()

    results = []

    # _load_mob
    r_mob = MagicMock()
    if mob_row:
        r_mob.mappings.return_value.first.return_value = mob_row
    else:
        r_mob.mappings.return_value.first.return_value = None
    results.append(r_mob)

    # _load_members
    if members is not None:
        r_members = MagicMock()
        r_members.mappings.return_value = members
        results.append(r_members)

    # _load_harness
    r_harness = MagicMock()
    if harness_row:
        r_harness.mappings.return_value.first.return_value = harness_row
    else:
        r_harness.mappings.return_value.first.return_value = None
    if members is not None:
        results.append(r_harness)

    # All subsequent calls (INSERT/UPDATE for execution, steps) just succeed
    generic = MagicMock()
    generic.rowcount = 1

    def side_effect_fn(*args, **kwargs):
        if results:
            return results.pop(0)
        return generic

    session.execute = AsyncMock(side_effect=side_effect_fn)
    session.commit = AsyncMock()

    return MOBOrchestrator(session), session


class TestSerialPipeline:

    @pytest.mark.asyncio
    async def test_serial_executes_agents_in_order(self):
        """Serial pipeline processes members sequentially and returns steps."""
        members = _make_members("Agent A", "Agent B", "Agent C")
        orchestrator, session = _setup_orchestrator(
            mob_row=_make_mob_row("serial_pipeline"),
            members=members,
            harness_row=_make_harness_row(),
        )

        result = await orchestrator.execute("mob-1", "user-1", {"task": "analyze"})

        assert result["status"] == "completed"
        steps = result["result"]["steps"]
        assert len(steps) == 3
        assert steps[0]["agent_name"] == "Agent A"
        assert steps[1]["agent_name"] == "Agent B"
        assert steps[2]["agent_name"] == "Agent C"

    @pytest.mark.asyncio
    async def test_serial_pipes_output_to_next_input(self):
        """Each serial step's output becomes the next step's input context."""
        members = _make_members("Agent A", "Agent B")
        orchestrator, session = _setup_orchestrator(
            mob_row=_make_mob_row("serial_pipeline"),
            members=members,
            harness_row=_make_harness_row(),
        )

        result = await orchestrator.execute("mob-1", "user-1", {"task": "pipeline"})

        steps = result["result"]["steps"]
        # Step 2 should have received output from step 1
        # The _invoke_agent stub returns a dict with agent_id, etc.
        assert steps[1]["output"]["agent_name"] == "Agent B"
        # The final_output should be the last step
        assert result["result"]["final_output"]["agent_name"] == "Agent B"


class TestParallelExecution:

    @pytest.mark.asyncio
    async def test_parallel_executes_all_agents(self):
        """Parallel topology runs all agents and returns results for each."""
        members = _make_members("Worker A", "Worker B", "Worker C")
        orchestrator, session = _setup_orchestrator(
            mob_row=_make_mob_row("parallel"),
            members=members,
            harness_row=_make_harness_row(),
        )

        result = await orchestrator.execute("mob-1", "user-1", {"task": "parallel work"})

        assert result["status"] == "completed"
        parallel_results = result["result"]["results"]
        assert len(parallel_results) == 3


class TestSupervisorExecutor:

    @pytest.mark.asyncio
    async def test_supervisor_found_by_role(self):
        """Supervisor topology correctly identifies the supervisor agent by role."""
        members = _make_members(
            ("executor", "Worker A"),
            ("supervisor", "Boss"),
            ("executor", "Worker B"),
        )
        orchestrator, session = _setup_orchestrator(
            mob_row=_make_mob_row("supervisor_executor"),
            members=members,
            harness_row=_make_harness_row(),
        )

        result = await orchestrator.execute("mob-1", "user-1", {"task": "supervised task"})

        assert result["status"] == "completed"
        # The final_review should come from the supervisor
        assert result["result"]["final_review"]["agent_name"] == "Boss"

    @pytest.mark.asyncio
    async def test_supervisor_fallback_to_first_member(self):
        """When no member has role 'supervisor', first member becomes supervisor."""
        members = _make_members(
            ("executor", "First Agent"),
            ("executor", "Second Agent"),
        )
        orchestrator, session = _setup_orchestrator(
            mob_row=_make_mob_row("supervisor_executor"),
            members=members,
            harness_row=_make_harness_row(),
        )

        result = await orchestrator.execute("mob-1", "user-1", {"task": "fallback"})

        assert result["status"] == "completed"
        # First member should act as supervisor
        assert result["result"]["final_review"]["agent_name"] == "First Agent"


class TestCancelExecution:

    @pytest.mark.asyncio
    async def test_cancel_updates_status(self):
        """cancel_execution UPDATEs status to 'cancelled'."""
        session = AsyncMock()
        r_update = MagicMock()
        r_update.rowcount = 1
        session.execute = AsyncMock(return_value=r_update)
        session.commit = AsyncMock()

        orchestrator = MOBOrchestrator(session)
        cancelled = await orchestrator.cancel_execution("exec-1")

        assert cancelled is True
        session.execute.assert_awaited_once()
        sql_text = str(session.execute.call_args[0][0])
        assert "cancelled" in sql_text
        session.commit.assert_awaited_once()


class TestExecutionEdgeCases:

    @pytest.mark.asyncio
    async def test_no_members_raises_value_error(self):
        """Execution with no members raises ValueError."""
        orchestrator, session = _setup_orchestrator(
            mob_row=_make_mob_row(),
            members=[],
            harness_row=_make_harness_row(),
        )

        with pytest.raises(ValueError, match="no members"):
            await orchestrator.execute("mob-1", "user-1", {"task": "empty"})

    @pytest.mark.asyncio
    async def test_mob_not_found_raises_value_error(self):
        """Execution against a nonexistent MOB raises ValueError."""
        orchestrator, session = _setup_orchestrator(
            mob_row=None,
        )

        with pytest.raises(ValueError, match="not found"):
            await orchestrator.execute("mob-999", "user-1", {"task": "missing"})
