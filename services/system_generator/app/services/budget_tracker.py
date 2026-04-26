"""Token budget tracking for Expert Agent sessions."""

import json
import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

DEFAULT_TOKEN_BUDGET = 50000  # tokens per session
DEFAULT_MAX_STEPS = 100


async def init_budget(
    session: AsyncSession,
    session_id: str,
    agent_id: str,
    workspace_id: str,
    user_id: str,
    token_budget: int | None = None,
) -> dict:
    """Initialize a session budget. Called when a new session starts."""
    budget = token_budget or DEFAULT_TOKEN_BUDGET
    try:
        await session.execute(
            text(
                "INSERT INTO harness.session_budgets"
                " (session_id, agent_id, workspace_id, user_id, token_budget, max_steps)"
                " VALUES (:sid, :aid, :wid, :uid, :budget, :steps)"
                " ON CONFLICT (session_id) DO NOTHING"
            ),
            {
                "sid": session_id, "aid": agent_id or session_id,
                "wid": workspace_id, "uid": user_id,
                "budget": budget, "steps": DEFAULT_MAX_STEPS,
            },
        )
        await session.commit()
    except Exception:
        logger.warning("Failed to init budget for session %s (non-fatal)", session_id, exc_info=True)

    return {"token_budget": budget, "token_spent": 0, "status": "active"}


async def record_usage(
    session: AsyncSession,
    session_id: str,
    input_tokens: int,
    output_tokens: int,
) -> dict[str, Any]:
    """Record token usage for a session turn. Returns budget status."""
    total_tokens = input_tokens + output_tokens

    try:
        result = await session.execute(
            text(
                "UPDATE harness.session_budgets"
                " SET token_spent = token_spent + :tokens,"
                "     steps_taken = steps_taken + 1"
                " WHERE session_id = :sid"
                " RETURNING token_budget, token_spent, max_steps, steps_taken, status"
            ),
            {"tokens": total_tokens, "sid": session_id},
        )
        await session.commit()
        row = result.mappings().first()
        if not row:
            return {"token_budget": 0, "token_spent": 0, "budget_exceeded": False, "status": "active"}

        budget = row["token_budget"] or DEFAULT_TOKEN_BUDGET
        spent = row["token_spent"]
        exceeded = spent >= budget

        if exceeded and row["status"] == "active":
            await session.execute(
                text(
                    "UPDATE harness.session_budgets"
                    " SET status = 'budget_exceeded', paused_at = NOW()"
                    " WHERE session_id = :sid"
                ),
                {"sid": session_id},
            )
            await session.commit()

        return {
            "token_budget": budget,
            "token_spent": spent,
            "tokens_this_turn": total_tokens,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "steps_taken": row["steps_taken"],
            "budget_exceeded": exceeded,
            "budget_remaining": max(0, budget - spent),
            "status": "budget_exceeded" if exceeded else "active",
        }
    except Exception:
        logger.warning("Failed to record usage for session %s (non-fatal)", session_id, exc_info=True)
        return {"token_budget": 0, "token_spent": 0, "budget_exceeded": False, "status": "active"}


async def get_budget(session: AsyncSession, session_id: str) -> dict | None:
    """Get current budget status for a session."""
    try:
        result = await session.execute(
            text(
                "SELECT token_budget, token_spent, max_steps, steps_taken,"
                " max_tool_failures, tool_failures, status, paused_at, resumed_at"
                " FROM harness.session_budgets WHERE session_id = :sid"
            ),
            {"sid": session_id},
        )
        row = result.mappings().first()
        if not row:
            return None
        budget = row["token_budget"] or DEFAULT_TOKEN_BUDGET
        return {
            "token_budget": budget,
            "token_spent": row["token_spent"],
            "budget_remaining": max(0, budget - row["token_spent"]),
            "steps_taken": row["steps_taken"],
            "max_steps": row["max_steps"],
            "status": row["status"],
            "budget_exceeded": row["status"] == "budget_exceeded",
        }
    except Exception:
        logger.warning("Failed to get budget for session %s", session_id, exc_info=True)
        return None


async def extend_budget(
    session: AsyncSession,
    session_id: str,
    additional_tokens: int,
) -> dict | None:
    """Extend the budget for a session (admin approval)."""
    try:
        result = await session.execute(
            text(
                "UPDATE harness.session_budgets"
                " SET token_budget = token_budget + :extra,"
                "     status = 'active',"
                "     resumed_at = NOW()"
                " WHERE session_id = :sid"
                " RETURNING token_budget, token_spent, status"
            ),
            {"extra": additional_tokens, "sid": session_id},
        )
        await session.commit()
        row = result.mappings().first()
        if not row:
            return None
        return {
            "token_budget": row["token_budget"],
            "token_spent": row["token_spent"],
            "budget_remaining": max(0, row["token_budget"] - row["token_spent"]),
            "status": row["status"],
        }
    except Exception:
        logger.warning("Failed to extend budget for session %s", session_id, exc_info=True)
        return None
