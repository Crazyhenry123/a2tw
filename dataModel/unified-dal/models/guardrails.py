"""
guardrails.py — ORM models for the ``guardrails`` PostgreSQL schema.

Entities: GuardrailConfig, GuardrailTemplate, GuardrailViolation
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin, UUIDMixin


# ── Enums ────────────────────────────────────────────────────────────────────


class OwnerType(str, enum.Enum):
    user = "user"
    organization = "organization"


class ScopeType(str, enum.Enum):
    input = "input"
    output = "output"
    behavioral = "behavioral"


# ── Models ───────────────────────────────────────────────────────────────────


class GuardrailConfig(UUIDMixin, TimestampMixin, Base):
    """A guardrail configuration — input, output, or behavioral rules owned by a user or org."""

    __tablename__ = "guardrail_configs"
    __table_args__ = {"schema": "guardrails"}

    # Cross-schema reference — no FK; could be user or org admin
    owner_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    owner_type: Mapped[OwnerType] = mapped_column(
        Enum(OwnerType, name="guardrail_owner_type", schema="guardrails"),
        nullable=False,
    )
    scope_type: Mapped[ScopeType] = mapped_column(
        Enum(ScopeType, name="guardrail_scope_type", schema="guardrails"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    rules: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    is_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # relationships
    violations: Mapped[list[GuardrailViolation]] = relationship(
        "GuardrailViolation", back_populates="guardrail",
    )


class GuardrailTemplate(UUIDMixin, TimestampMixin, Base):
    """Reusable guardrail template with input, output, and behavioral rule sets."""

    __tablename__ = "guardrail_templates"
    __table_args__ = {"schema": "guardrails"}

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    # Cross-schema reference
    owner_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    owner_type: Mapped[OwnerType] = mapped_column(
        Enum(OwnerType, name="guardrail_owner_type", schema="guardrails", create_type=False),
        nullable=False,
    )
    is_mandatory: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    input_rules: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    output_rules: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    behavioral_rules: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    reference_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class GuardrailViolation(UUIDMixin, Base):
    """Record of a guardrail rule violation by an agent."""

    __tablename__ = "guardrail_violations"
    __table_args__ = {"schema": "guardrails"}

    guardrail_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("guardrails.guardrail_configs.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Cross-schema reference — no FK to agents.agents
    agent_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    scope_type: Mapped[ScopeType] = mapped_column(
        Enum(ScopeType, name="guardrail_scope_type", schema="guardrails", create_type=False),
        nullable=False,
    )
    violation_detail: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # relationships
    guardrail: Mapped[GuardrailConfig] = relationship(
        "GuardrailConfig", back_populates="violations",
    )
