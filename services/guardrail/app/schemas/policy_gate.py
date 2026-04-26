"""Policy gate schemas for tool-call evaluation and decision records."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class ToolCallEvaluateRequest(BaseModel):
    agent_id: str
    session_id: str | None = None
    mob_id: str | None = None
    tool_name: str
    tool_args: dict[str, Any] | None = None


class ToolCallDecisionResponse(BaseModel):
    decision: str  # ALLOW, DENY, DEFER, STEP_UP, MODIFY
    decision_id: str
    policy_ids: list[str] = []
    reason: str | None = None
    modified_args: dict[str, Any] | None = None
    latency_ms: int = 0


class ToolCallDecisionRecord(BaseModel):
    id: str
    agent_id: str
    session_id: str | None = None
    mob_id: str | None = None
    tool_name: str
    tool_args: dict[str, Any] | None = None
    decision: str
    policy_ids: list[str] = []
    reason: str | None = None
    latency_ms: int | None = None
    decided_at: str
