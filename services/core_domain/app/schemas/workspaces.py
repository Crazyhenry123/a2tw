"""Workspace request/response schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class WorkspaceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    business_scenario: str = ""


class WorkspaceUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    business_scenario: str | None = None
    status: str | None = None


class WorkspaceMOBAssignment(BaseModel):
    mob_id: str


class WorkspaceCredentialAssignment(BaseModel):
    resource_name: str
    resource_type: str


class WorkspaceKBAssignment(BaseModel):
    knowledge_base_id: str


class WorkspaceResponse(BaseModel):
    id: str
    user_id: str
    name: str
    description: str
    business_scenario: str
    status: str
    mob_ids: list[str] = Field(default_factory=list)
    credential_names: list[str] = Field(default_factory=list)
    knowledge_base_ids: list[str] = Field(default_factory=list)
    data_source_ids: list[str] = Field(default_factory=list)
    created_at: str
    updated_at: str


class WorkspaceListResponse(BaseModel):
    items: list[WorkspaceResponse]
    total: int
    offset: int
    limit: int


class ReadinessResult(BaseModel):
    score: int = Field(..., ge=0, le=100)
    checks: dict
    ready: bool
    missing: list[str] = Field(default_factory=list)
