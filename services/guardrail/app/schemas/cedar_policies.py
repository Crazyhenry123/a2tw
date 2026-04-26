"""Cedar policy schemas for compile, CRUD, and push operations."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


# ── CRUD Models ───────────────────────────────────────────────────

class CedarPolicyCreate(BaseModel):
    cedar_text: str
    scope_level: str = "organization"
    scope_id: str | None = None
    guardrail_id: str | None = None


class CedarPolicyUpdate(BaseModel):
    cedar_text: str | None = None
    status: str | None = None


class CedarPolicyResponse(BaseModel):
    id: str
    guardrail_id: str | None = None
    cedar_text: str
    policy_store_id: str | None = None
    agentcore_policy_id: str | None = None
    scope_level: str
    scope_id: str | None = None
    version: int
    status: str
    compiled_at: datetime | None = None
    compiled_by: str | None = None


# ── Compile Models ────────────────────────────────────────────────

class CompileRequest(BaseModel):
    guardrail_id: str | None = None
    agent_id: str | None = None
    mob_id: str | None = None
    description: str | None = None


class CompileResponse(BaseModel):
    policy_id: str
    cedar_text: str
    scope_level: str
    status: str


# ── Push Model ────────────────────────────────────────────────────

class PushRequest(BaseModel):
    region: str = "us-east-1"
    endpoint_url: str | None = None
