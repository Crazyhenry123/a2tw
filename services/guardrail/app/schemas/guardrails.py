"""Guardrail config schemas — structured Bedrock policy types."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

ScopeType = Literal["input", "output", "behavioral"]

# ── Bedrock Policy Sub-Models ──────────────────────────────────────

class ContentFilter(BaseModel):
    type: str = "HATE"  # SEXUAL, VIOLENCE, HATE, INSULTS, MISCONDUCT, PROMPT_ATTACK
    input_strength: str = "MEDIUM"  # NONE, LOW, MEDIUM, HIGH
    output_strength: str = "MEDIUM"

class DeniedTopic(BaseModel):
    name: str
    definition: str
    examples: list[str] = Field(default_factory=list)

class WordFilterConfig(BaseModel):
    managed_word_lists: list[str] = Field(default_factory=list)  # e.g. ["PROFANITY"]
    custom_words: list[str] = Field(default_factory=list)

class PIIEntity(BaseModel):
    type: str  # EMAIL, PHONE, US_SOCIAL_SECURITY_NUMBER, CREDIT_DEBIT_CARD_NUMBER, AWS_ACCESS_KEY, etc.
    action: str = "ANONYMIZE"  # BLOCK or ANONYMIZE

class RegexPattern(BaseModel):
    name: str
    pattern: str
    action: str = "BLOCK"

class SensitiveInfoConfig(BaseModel):
    pii_entities: list[PIIEntity] = Field(default_factory=list)
    regex_patterns: list[RegexPattern] = Field(default_factory=list)

class ContextualGroundingConfig(BaseModel):
    grounding_threshold: float = 0.7
    relevance_threshold: float = 0.7

# ── CRUD Models ────────────────────────────────────────────────────

class GuardrailCreate(BaseModel):
    name: str
    scope_type: ScopeType
    is_mandatory: bool = False
    description: str = ""
    # Bedrock policy configs (all optional)
    content_filters: list[ContentFilter] | None = None
    denied_topics: list[DeniedTopic] | None = None
    word_filters: WordFilterConfig | None = None
    sensitive_info_filters: SensitiveInfoConfig | None = None
    contextual_grounding: ContextualGroundingConfig | None = None

class GuardrailUpdate(BaseModel):
    name: str | None = None
    scope_type: ScopeType | None = None
    is_mandatory: bool | None = None
    description: str | None = None
    content_filters: list[ContentFilter] | None = None
    denied_topics: list[DeniedTopic] | None = None
    word_filters: WordFilterConfig | None = None
    sensitive_info_filters: SensitiveInfoConfig | None = None
    contextual_grounding: ContextualGroundingConfig | None = None

class GuardrailResponse(BaseModel):
    id: str
    owner_id: str
    scope_type: str
    name: str
    description: str = ""
    is_mandatory: bool
    # Structured policy configs (extracted from rules JSONB)
    content_filters: list[dict[str, Any]] | None = None
    denied_topics: list[dict[str, Any]] | None = None
    word_filters: dict[str, Any] | None = None
    sensitive_info_filters: dict[str, Any] | None = None
    contextual_grounding: dict[str, Any] | None = None
    # Bedrock sync status
    bedrock_guardrail_id: str | None = None
    bedrock_version: str | None = None
    sync_status: str | None = None  # synced, pending, error, null
    last_synced_at: str | None = None
    # Legacy
    rules: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime
