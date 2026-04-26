"""Unit tests for MultiLevelMemoryManager — memory retrieval, blackboard, promotion, eviction."""

import json

import pytest
from unittest.mock import AsyncMock, MagicMock

from services.system_generator.app.services.multilevel_memory import (
    MultiLevelMemoryManager,
    BUDGET_SPLIT,
    DEFAULT_TOTAL_TOKEN_BUDGET,
)


def _make_mock_session():
    session = AsyncMock()
    session.execute = AsyncMock()
    session.commit = AsyncMock()
    return session


def _make_mock_redis():
    redis = AsyncMock()
    redis.get = AsyncMock()
    redis.set = AsyncMock()
    redis.delete = AsyncMock()
    redis.scan_iter = MagicMock()  # Must be sync because it's used in `async for`
    return redis


class TestGetAllRelevantMemories:

    @pytest.mark.asyncio
    async def test_returns_formatted_string_with_all_sections(self):
        """get_all_relevant_memories returns a multi-section formatted string."""
        session = _make_mock_session()
        redis = _make_mock_redis()

        # System memories query
        r_system = MagicMock()
        r_system.mappings.return_value = [
            {"content": "User prefers concise answers", "category": "preference", "relevance_score": 0.9},
        ]

        # Workspace MOB IDs query
        r_mob_ids = MagicMock()
        r_mob_ids.mappings.return_value = [{"mob_id": "mob-1"}]

        # MOB design notes query
        r_mob_notes = MagicMock()
        r_mob_notes.mappings.return_value = [
            {"mob_name": "Data Pipeline", "content": "Team decided to use Python", "relevance_score": 0.8},
        ]

        # Persona memories query
        r_persona = MagicMock()
        r_persona.mappings.return_value = [
            {"content": "I am a code reviewer", "category": "identity", "relevance_score": 0.95},
        ]

        # UPDATE last_accessed_at (no return needed)
        r_update = MagicMock()

        session.execute = AsyncMock(side_effect=[
            r_system,       # _get_system_memories
            r_mob_ids,      # _get_workspace_mob_notes — mob ID lookup
            r_mob_notes,    # _get_workspace_mob_notes — design notes
            r_persona,      # _get_persona_memories
            r_update,       # UPDATE last_accessed_at
        ])

        mgr = MultiLevelMemoryManager(session, redis_client=redis)
        result = await mgr.get_all_relevant_memories(
            user_id="user-1",
            workspace_id="ws-1",
        )

        assert "Cross-Workspace Knowledge" in result
        assert "User prefers concise answers" in result
        assert "Team Design Notes" in result
        assert "Team decided to use Python" in result
        assert "Your Memory" in result
        assert "code reviewer" in result


class TestTokenBudgetSplit:

    def test_budget_allocation_splits_correctly(self):
        """BUDGET_SPLIT fractions sum to 1.0 and have expected ratios."""
        total = sum(BUDGET_SPLIT.values())
        assert abs(total - 1.0) < 0.001

        assert BUDGET_SPLIT["persona"] == 0.70
        assert BUDGET_SPLIT["system"] == 0.10
        assert BUDGET_SPLIT["mob_design_notes"] == 0.20

    def test_budget_calculation_from_total(self):
        """Token budgets per tier are calculated correctly from total."""
        total = 4000
        system_budget = int(total * BUDGET_SPLIT["system"])
        persona_budget = int(total * BUDGET_SPLIT["persona"])
        mob_budget = int(total * BUDGET_SPLIT["mob_design_notes"])

        assert system_budget == 400
        assert persona_budget == 2800
        assert mob_budget == 800


class TestBlackboardWriteRead:

    @pytest.mark.asyncio
    async def test_write_and_read_roundtrip(self):
        """write_to_blackboard and read_from_blackboard preserve the value."""
        session = _make_mock_session()
        redis = _make_mock_redis()

        # Simulate the TTL lookup for write_to_blackboard
        r_ttl = MagicMock()
        r_ttl.mappings.return_value.first.return_value = {"deadlock_timeout_ms": 60000}
        session.execute = AsyncMock(return_value=r_ttl)

        value = {"status": "running", "step": 3}
        redis.get = AsyncMock(return_value=json.dumps(value))

        mgr = MultiLevelMemoryManager(session, redis_client=redis)

        # Write
        await mgr.write_to_blackboard("mob-1", "progress", value)
        redis.set.assert_awaited_once()
        call_args = redis.set.call_args
        assert call_args[0][0] == "mob:mob-1:blackboard:progress"

        # Read
        result = await mgr.read_from_blackboard("mob-1", "progress")
        assert result == value


class TestPromoteToSystem:

    @pytest.mark.asyncio
    async def test_promote_updates_workspace_to_null(self):
        """promote_to_system sets workspace_id = NULL via UPDATE."""
        session = _make_mock_session()

        r_update = MagicMock()
        r_update.rowcount = 1
        session.execute = AsyncMock(return_value=r_update)

        mgr = MultiLevelMemoryManager(session)
        result = await mgr.promote_to_system("memory-123")

        assert result is True
        session.execute.assert_awaited_once()
        sql_text = str(session.execute.call_args[0][0])
        assert "UPDATE" in sql_text
        assert "workspace_id = NULL" in sql_text
        session.commit.assert_awaited_once()


class TestEnforceCapacity:

    @pytest.mark.asyncio
    async def test_evicts_lowest_relevance_memories(self):
        """enforce_capacity deletes lowest-relevance memories when over budget."""
        session = _make_mock_session()

        # 1. Config: max_capacity_tokens = 1000
        r_config = MagicMock()
        r_config.mappings.return_value.first.return_value = {"max_capacity_tokens": 1000}

        # 2. Current usage: 1500 tokens (over by 500)
        r_usage = MagicMock()
        r_usage.scalar.return_value = 1500

        # 3. Candidates ordered by relevance ASC
        r_candidates = MagicMock()
        r_candidates.mappings.return_value = [
            {"id": "mem-1", "token_count": 300},
            {"id": "mem-2", "token_count": 250},
        ]

        # 4 & 5. DELETE calls for mem-1 and mem-2
        r_del1 = MagicMock()
        r_del2 = MagicMock()

        session.execute = AsyncMock(
            side_effect=[r_config, r_usage, r_candidates, r_del1, r_del2]
        )

        mgr = MultiLevelMemoryManager(session)
        evicted = await mgr.enforce_capacity("mob-1")

        assert evicted == 2
        session.commit.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_no_eviction_when_under_budget(self):
        """enforce_capacity returns 0 when usage is within limits."""
        session = _make_mock_session()

        r_config = MagicMock()
        r_config.mappings.return_value.first.return_value = {"max_capacity_tokens": 5000}

        r_usage = MagicMock()
        r_usage.scalar.return_value = 2000

        session.execute = AsyncMock(side_effect=[r_config, r_usage])

        mgr = MultiLevelMemoryManager(session)
        evicted = await mgr.enforce_capacity("mob-1")

        assert evicted == 0
