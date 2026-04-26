"""Quota request/response schemas."""

from pydantic import BaseModel


class QuotaTemplateCreate(BaseModel):
    name: str
    max_workspaces: int = 5
    max_mobs_per_workspace: int = 10
    max_agents: int = 50
    max_deployed_systems: int = 5
    monthly_token_limit: int = 10000000
    storage_limit_bytes: int = 10737418240


class QuotaTemplateUpdate(BaseModel):
    name: str | None = None
    max_workspaces: int | None = None
    max_mobs_per_workspace: int | None = None
    max_agents: int | None = None
    max_deployed_systems: int | None = None
    monthly_token_limit: int | None = None
    storage_limit_bytes: int | None = None


class QuotaTemplateResponse(BaseModel):
    id: str
    name: str
    max_workspaces: int
    max_mobs_per_workspace: int
    max_agents: int
    max_deployed_systems: int
    monthly_token_limit: int
    storage_limit_bytes: int
    created_at: str
    updated_at: str


class QuotaCheckRequest(BaseModel):
    user_id: str
    resource_type: str


class QuotaCheckResult(BaseModel):
    user_id: str
    resource_type: str
    current_usage: int
    limit: int
    remaining: int
    allowed: bool


class QuotaConsumeRequest(BaseModel):
    user_id: str
    resource_type: str
    amount: int = 1


class QuotaConsumeResult(BaseModel):
    success: bool
    new_usage: int
    limit: int
    remaining: int
