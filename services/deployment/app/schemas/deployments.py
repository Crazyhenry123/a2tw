"""Deployment schemas."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class BuildRequest(BaseModel):
    proposal_id: str
    workspace_id: str


class DeploymentResponse(BaseModel):
    id: str
    proposal_id: str
    workspace_id: str
    user_id: str
    status: str
    current_step: str = ""
    total_steps: int = 8
    started_at: datetime
    completed_at: datetime | None = None
    agentcore_resources: dict[str, Any] | None = None
    error: str | None = None
    # Phase 5: last-successful-step cursor + retry counter, written by the
    # orchestrator after each successful step and when run_from_step() is
    # invoked. Let the timeline UI surface "retry #N of step X".
    checkpoint_step: str | None = None
    retry_count: int = 0
    # Populated when the deployment is soft-deleted via DELETE /deployments/{id}.
    # Surfaced so ``?include_deleted=true`` list responses can render
    # "deleted at <ts>" in the UI.
    deleted_at: datetime | None = None
