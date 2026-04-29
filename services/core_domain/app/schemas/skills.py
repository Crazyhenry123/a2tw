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
    # Phase 6: when present, body is parsed as SKILL.md frontmatter;
    # router enforces validity and populates definition.skill_md,
    # definition.frontmatter_name, definition.frontmatter_description
    # so the package builder can emit the exact authored bytes.
    skill_md: str | None = Field(
        default=None,
        max_length=64_000,  # ~64KB cap keeps /skills POST within ALB idle
    )


class SkillUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    definition: dict | None = None
    input_schema: dict | None = None
    output_schema: dict | None = None
    skill_md: str | None = Field(default=None, max_length=64_000)


class FrontmatterValidateRequest(BaseModel):
    skill_md: str = Field(..., min_length=1, max_length=64_000)


class FrontmatterValidateResponse(BaseModel):
    ok: bool
    name: str | None = None
    description: str | None = None
    body_preview: str | None = None  # first 500 chars after frontmatter
    error: str | None = None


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
