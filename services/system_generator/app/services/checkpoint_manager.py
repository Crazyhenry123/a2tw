"""Save and restore agent state at rollback points during multi-step tasks."""
from __future__ import annotations

import hashlib
import json
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class CheckpointManager:
    """Save and restore agent state at rollback points during multi-step tasks.

    Writes to harness.agent_checkpoints table which already exists:
    - id UUID PK
    - session_id UUID NOT NULL
    - step_number INT NOT NULL
    - agent_state JSONB (serialized context)
    - tool_results JSONB (completed tool outputs)
    - is_rollback_point BOOLEAN DEFAULT FALSE
    - created_at TIMESTAMPTZ
    """

    async def create_checkpoint(
        self,
        session: AsyncSession,
        session_id: str,
        step_number: int,
        agent_state: dict,
        tool_results: dict,
        is_rollback_point: bool = False,
    ) -> str:
        """Create a checkpoint. Returns checkpoint_id."""
        checkpoint_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        await session.execute(
            text(
                "INSERT INTO harness.agent_checkpoints"
                " (id, session_id, step_number, agent_state, tool_results,"
                "  is_rollback_point, created_at)"
                " VALUES (:id, :sid, :step, :state, :tools, :rollback, :ts)"
            ),
            {
                "id": checkpoint_id,
                "sid": session_id,
                "step": step_number,
                "state": json.dumps(agent_state),
                "tools": json.dumps(tool_results),
                "rollback": is_rollback_point,
                "ts": now,
            },
        )
        await session.commit()
        return checkpoint_id

    async def get_checkpoint(
        self, session: AsyncSession, checkpoint_id: str
    ) -> dict | None:
        """Get a single checkpoint by ID."""
        result = await session.execute(
            text(
                "SELECT id, session_id, step_number, agent_state, tool_results,"
                " is_rollback_point, created_at"
                " FROM harness.agent_checkpoints WHERE id = :id"
            ),
            {"id": checkpoint_id},
        )
        row = result.mappings().first()
        if not row:
            return None
        return _row_to_dict(row)

    async def list_checkpoints(
        self, session: AsyncSession, session_id: str
    ) -> list[dict]:
        """List all checkpoints for a session, ordered by step_number."""
        result = await session.execute(
            text(
                "SELECT id, session_id, step_number, agent_state, tool_results,"
                " is_rollback_point, created_at"
                " FROM harness.agent_checkpoints"
                " WHERE session_id = :sid"
                " ORDER BY step_number ASC"
            ),
            {"sid": session_id},
        )
        return [_row_to_dict(row) for row in result.mappings()]

    async def get_latest_rollback_point(
        self, session: AsyncSession, session_id: str
    ) -> dict | None:
        """Get the most recent checkpoint marked as a rollback point."""
        result = await session.execute(
            text(
                "SELECT id, session_id, step_number, agent_state, tool_results,"
                " is_rollback_point, created_at"
                " FROM harness.agent_checkpoints"
                " WHERE session_id = :sid AND is_rollback_point = TRUE"
                " ORDER BY step_number DESC LIMIT 1"
            ),
            {"sid": session_id},
        )
        row = result.mappings().first()
        if not row:
            return None
        return _row_to_dict(row)

    async def rollback_to(
        self, session: AsyncSession, session_id: str, checkpoint_id: str
    ) -> dict:
        """Rollback session to a checkpoint.

        1. Fetch the checkpoint's agent_state
        2. Restore the generation_sessions.messages to the checkpoint's messages
        3. Delete all checkpoints after this one
        4. Return the restored state
        """
        # Read checkpoint
        result = await session.execute(
            text(
                "SELECT id, session_id, step_number, agent_state, tool_results,"
                " is_rollback_point, created_at"
                " FROM harness.agent_checkpoints"
                " WHERE id = :id AND session_id = :sid"
            ),
            {"id": checkpoint_id, "sid": session_id},
        )
        row = result.mappings().first()
        if not row:
            raise ValueError(f"Checkpoint {checkpoint_id} not found for session {session_id}")

        checkpoint = _row_to_dict(row)
        agent_state = checkpoint["agent_state"]
        step_number = checkpoint["step_number"]

        # Restore messages on the generation session
        messages = agent_state.get("messages", [])
        await session.execute(
            text(
                "UPDATE generator.generation_sessions"
                " SET messages = :messages"
                " WHERE id = :sid"
            ),
            {"messages": json.dumps(messages), "sid": session_id},
        )

        # Delete all checkpoints after this one
        await session.execute(
            text(
                "DELETE FROM harness.agent_checkpoints"
                " WHERE session_id = :sid AND step_number > :step"
            ),
            {"sid": session_id, "step": step_number},
        )
        await session.commit()

        return checkpoint

    async def prune_checkpoints(
        self, session: AsyncSession, session_id: str, keep_last_n: int = 5
    ) -> int:
        """Delete old checkpoints, keeping the last N plus any rollback points.

        Returns count deleted.
        """
        # Find the step_number cutoff: keep the last N by step_number
        result = await session.execute(
            text(
                "SELECT step_number FROM harness.agent_checkpoints"
                " WHERE session_id = :sid"
                " ORDER BY step_number DESC"
                " LIMIT 1 OFFSET :offset"
            ),
            {"sid": session_id, "offset": keep_last_n - 1},
        )
        cutoff_row = result.mappings().first()
        if not cutoff_row:
            # Fewer than keep_last_n checkpoints exist; nothing to prune
            return 0

        cutoff_step = cutoff_row["step_number"]

        # Delete checkpoints older than cutoff that are NOT rollback points
        delete_result = await session.execute(
            text(
                "DELETE FROM harness.agent_checkpoints"
                " WHERE session_id = :sid"
                "   AND step_number < :cutoff"
                "   AND is_rollback_point = FALSE"
            ),
            {"sid": session_id, "cutoff": cutoff_step},
        )
        await session.commit()
        return delete_result.rowcount  # type: ignore[return-value]

    async def should_auto_checkpoint(
        self, step_number: int, interval: int = 5
    ) -> bool:
        """Determine if an auto-checkpoint should be created based on step interval."""
        return step_number > 0 and step_number % interval == 0

    async def build_agent_state(
        self,
        session: AsyncSession,
        session_id: str,
        model_id: str,
        system_prompt: str,
        tool_context: dict | None = None,
    ) -> dict:
        """Build the agent_state JSONB from current session state."""
        result = await session.execute(
            text(
                "SELECT messages FROM generator.generation_sessions WHERE id = :sid"
            ),
            {"sid": session_id},
        )
        row = result.mappings().first()
        messages = []
        if row:
            raw = row["messages"]
            messages = raw if isinstance(raw, list) else json.loads(raw)

        return {
            "messages": messages,
            "model_id": model_id,
            "system_prompt_hash": hashlib.sha256(system_prompt.encode()).hexdigest(),
            "tool_context": tool_context or {},
            "step_metadata": {
                "checkpoint_created_at": datetime.now(timezone.utc).isoformat(),
            },
        }


def _row_to_dict(row) -> dict:
    """Convert a DB row mapping to a checkpoint dict."""
    agent_state = row["agent_state"]
    if isinstance(agent_state, str):
        agent_state = json.loads(agent_state)

    tool_results = row["tool_results"]
    if isinstance(tool_results, str):
        tool_results = json.loads(tool_results)

    return {
        "id": str(row["id"]),
        "session_id": str(row["session_id"]),
        "step_number": row["step_number"],
        "agent_state": agent_state,
        "tool_results": tool_results,
        "is_rollback_point": row["is_rollback_point"],
        "created_at": row["created_at"],
    }
