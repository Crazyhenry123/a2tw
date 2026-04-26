"""Runtime-role schemas.

Runtime roles are IAM role ARNs that deployed AI systems assume at runtime.
Distinct from credential_profiles (AWS access keys for control-plane calls).
"""
from typing import Literal

from pydantic import BaseModel, Field


class RuntimeRoleRegister(BaseModel):
    """Register an existing IAM role ARN (BYO pattern)."""

    workspace_id: str
    arn: str = Field(..., description="arn:aws:iam::<acct>:role/<name>")
    name: str = Field(..., min_length=1, max_length=128)
    description: str | None = None


class RuntimeRoleScopedTemplateCreate(BaseModel):
    """Platform creates a workspace-scoped IAM role in the customer's account."""

    workspace_id: str
    name: str = Field(..., min_length=1, max_length=64)
    # Which capabilities this role needs. Defaults cover the standard agent
    # surface; advanced callers can narrow or extend these.
    allow_bedrock_invoke: bool = True
    allow_kb_retrieve: bool = True
    allow_s3_workspace_data: bool = True
    allow_dynamodb_memory: bool = True
    allow_secrets_workspace: bool = True


class RuntimeRoleResponse(BaseModel):
    id: str
    user_id: str
    workspace_id: str
    arn: str
    name: str
    source: Literal["byo", "scoped_template", "default"]
    description: str | None = None
    created_at: str
    updated_at: str


class RuntimeRoleListResponse(BaseModel):
    items: list[RuntimeRoleResponse]
    total: int
