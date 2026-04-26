"""MOB request/response schemas."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class MOBCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    target_task: str = ""
    topology_type: Literal[
        "serial_pipeline", "parallel", "supervisor_executor", "custom",
    ] = "serial_pipeline"
    agent_ids: list[str] = Field(default_factory=list)
    instructions: str = ""


class MOBUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    target_task: str | None = None
    topology_type: str | None = None
    status: str | None = None
    instructions: str | None = None


class MOBMemberAdd(BaseModel):
    agent_id: str
    role_in_mob: str | None = None
    execution_order: int | None = None


class MOBMCPServerAdd(BaseModel):
    catalog_id: str
    resource_name: str


class MOBMCPServerResponse(BaseModel):
    catalog_id: str
    resource_name: str


class MOBMemberResponse(BaseModel):
    agent_id: str
    role_in_mob: str | None = None
    execution_order: int | None = None


class MOBResponse(BaseModel):
    id: str
    user_id: str
    name: str
    description: str
    target_task: str
    topology_type: str
    status: str
    instructions: str = ""
    members: list[MOBMemberResponse] = Field(default_factory=list)
    mcp_servers: list[MOBMCPServerResponse] = Field(default_factory=list)
    created_at: str
    updated_at: str


class MOBListResponse(BaseModel):
    items: list[MOBResponse]
    total: int
    offset: int
    limit: int
