"""Agent request/response schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class AgentCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    role_type: Literal[
        "data_analyst", "software_engineer", "test_engineer",
        "business_analyst", "custom",
    ] = "custom"
    model_id: str = Field("anthropic.claude-sonnet-4-6-v1", min_length=1, max_length=200)
    system_prompt: str | None = None
    skill_ids: list[str] | None = None


class AgentFromTemplate(BaseModel):
    template_id: str
    name: str = Field(..., min_length=1, max_length=200)
    customizations: dict | None = None


class AgentUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    model_id: str | None = None
    system_prompt: str | None = None
    status: str | None = None


class HarnessConfig(BaseModel):
    input_spec: dict = Field(default_factory=dict)
    output_spec: dict = Field(default_factory=dict)
    tool_failure: dict = Field(default_factory=lambda: {"strategy": "retry", "max_retries": 2})
    timeout: dict = Field(default_factory=lambda: {"step_timeout_ms": 60000, "total_timeout_ms": 600000})
    boundaries: dict = Field(default_factory=dict)


class AgentResponse(BaseModel):
    id: str
    user_id: str
    name: str
    description: str
    role_type: str
    model_id: str
    system_prompt: str
    status: str
    created_at: str
    updated_at: str
    skills: list[dict] = Field(default_factory=list)
    harness: dict | None = None


class AgentListResponse(BaseModel):
    items: list[AgentResponse]
    total: int
    offset: int
    limit: int


class SkillBindRequest(BaseModel):
    skill_ids: list[str]
