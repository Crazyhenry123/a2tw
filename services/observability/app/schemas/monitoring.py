"""Monitoring API schemas."""

from __future__ import annotations

from typing import Any
from pydantic import BaseModel, Field


class DeploymentSummary(BaseModel):
    id: str
    workspace_id: str
    user_id: str
    status: str
    runtime_id: str | None = None
    endpoint_id: str | None = None
    has_runtime: bool = False
    # Human-readable context — lets the dropdown render
    # "<Workspace name> · <system_type> · started <time>" instead of
    # a raw runtime_id slug. All three are optional because the join
    # can miss (proposal deleted, workspace renamed, etc.).
    workspace_name: str | None = None
    proposal_id: str | None = None
    system_type: str | None = None
    started_at: str | None = None


class MetricsResponse(BaseModel):
    deployment_id: str
    runtime_id: str | None
    period_minutes: int
    collected_at: str | None = None
    runtime: dict[str, Any] = Field(default_factory=dict)
    gateway: dict[str, Any] = Field(default_factory=dict)
    health_score: dict[str, Any] = Field(default_factory=dict)
    available: bool = True
    reason: str | None = None
    ever_invoked: bool = False
    collector_failed: bool = False


class LogEvent(BaseModel):
    timestamp: str
    ingested_at: str
    message: str
    stream: str
    event_id: str | None = None


class LogsResponse(BaseModel):
    deployment_id: str
    runtime_id: str | None
    events: list[LogEvent] = Field(default_factory=list)
    next_token: str | None = None
    available: bool = True
    reason: str | None = None


class RuntimeStatusResponse(BaseModel):
    deployment_id: str
    runtime_id: str | None
    status: str
    endpoint_status: str | None = None
    last_updated_at: str | None = None
    failure_reason: str | None = None
    runtime_arn: str | None = None
    endpoint_arn: str | None = None
    runtime_version: str | None = None


class SessionEntry(BaseModel):
    session_id: str
    first_event_at: str | None = None
    last_event_at: str | None = None
    stored_bytes: int = 0


class SessionsResponse(BaseModel):
    deployment_id: str
    runtime_id: str | None
    sessions: list[SessionEntry] = Field(default_factory=list)
    available: bool = True
    reason: str | None = None
