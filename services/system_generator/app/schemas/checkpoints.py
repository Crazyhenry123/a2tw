"""Agent checkpoint schemas."""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class CheckpointCreate(BaseModel):
    is_rollback_point: bool = False


class CheckpointResponse(BaseModel):
    id: str
    session_id: str
    step_number: int
    is_rollback_point: bool
    created_at: datetime


class CheckpointDetail(BaseModel):
    id: str
    session_id: str
    step_number: int
    agent_state: dict
    tool_results: dict
    is_rollback_point: bool
    created_at: datetime


class RollbackResponse(BaseModel):
    checkpoint_id: str
    session_id: str
    step_number: int
    restored_at: datetime
