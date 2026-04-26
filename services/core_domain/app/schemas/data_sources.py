"""Data Source request/response schemas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

SourceType = Literal["s3_prefix", "dynamodb_table", "bedrock_kb", "rds_database", "opensearch_index"]


class DataSourceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    source_type: SourceType
    source_config: dict[str, Any] = Field(default_factory=dict)
    discovered_resource_arn: str | None = None
    region: str = "us-east-1"
    instructions: str = ""


class DataSourceUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    source_config: dict[str, Any] | None = None
    status: str | None = None
    instructions: str | None = None


class DataSourceBindRequest(BaseModel):
    mob_id: str | None = None
    workspace_id: str | None = None


class DataSourceResponse(BaseModel):
    id: str
    user_id: str
    name: str
    description: str
    source_type: str
    source_config: dict[str, Any]
    discovered_resource_arn: str | None = None
    region: str
    status: str
    instructions: str = ""
    mob_ids: list[str] = Field(default_factory=list)
    workspace_ids: list[str] = Field(default_factory=list)
    created_at: str
    updated_at: str


class DataSourceListResponse(BaseModel):
    items: list[DataSourceResponse]
    total: int
    offset: int
    limit: int
