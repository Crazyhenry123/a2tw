"""Tool request/response schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ToolCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    category: str = "general"
    tool_type: str = "api_call"
    definition: dict = Field(default_factory=dict)
    input_schema: dict = Field(default_factory=dict)
    output_schema: dict = Field(default_factory=dict)
    endpoint_config: dict = Field(default_factory=dict)


class ToolUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    definition: dict | None = None
    input_schema: dict | None = None
    output_schema: dict | None = None
    endpoint_config: dict | None = None


class ToolResponse(BaseModel):
    id: str
    name: str
    description: str
    category: str
    tool_type: str
    source: str
    owner_id: str | None = None
    status: str
    endpoint_config: dict | None = None
    current_version_id: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class ToolListResponse(BaseModel):
    items: list[ToolResponse]
    total: int
    offset: int
    limit: int


class ToolApprovalAction(BaseModel):
    action: str  # approve, reject, changes_requested
    comment: str | None = None
