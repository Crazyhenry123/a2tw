"""Skill request/response schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class SkillCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    category: str = "general"
    skill_type: str = "tool_invocation"
    definition: dict = Field(default_factory=dict)
    input_schema: dict = Field(default_factory=dict)
    output_schema: dict = Field(default_factory=dict)


class SkillUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    definition: dict | None = None
    input_schema: dict | None = None
    output_schema: dict | None = None


class SkillResponse(BaseModel):
    id: str
    name: str
    description: str
    category: str
    skill_type: str
    source: str
    owner_id: str | None = None
    status: str
    current_version_id: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class SkillListResponse(BaseModel):
    items: list[SkillResponse]
    total: int
    offset: int
    limit: int


class SkillApprovalAction(BaseModel):
    action: str  # approve, reject, changes_requested
    comment: str | None = None


class MarketplaceSearchParams(BaseModel):
    category: str | None = None
    role_type: str | None = None
    source: str | None = None
    query: str | None = None
    offset: int = 0
    limit: int = 50
