from datetime import datetime
from typing import Any
from pydantic import BaseModel

class ExecuteRequest(BaseModel):
    task_input: dict[str, Any]

class ExecutionResponse(BaseModel):
    execution_id: str
    mob_id: str
    status: str
    result: dict[str, Any] | None = None
    error: str | None = None

class ExecutionSummary(BaseModel):
    id: str
    mob_id: str
    status: str
    task_input: dict[str, Any] | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
    steps_completed: int = 0
    total_steps: int = 0
    started_at: str | None = None
    completed_at: str | None = None

class ExecutionListResponse(BaseModel):
    items: list[ExecutionSummary]
    total: int
    offset: int
    limit: int

class ExecutionStatusResponse(BaseModel):
    id: str
    mob_id: str
    status: str
    task_input: dict[str, Any] | None = None
    result: dict[str, Any] | None = None
    error: str | None = None
    steps_completed: int = 0
    total_steps: int = 0
    steps: list[dict[str, Any]] = []
    started_at: str | None = None
    completed_at: str | None = None
