"""
agents.py — ORM models for the ``agents`` PostgreSQL schema.

Entities: Agent, AgentSkillBinding, AgentToolBinding, AgentHarness, AgentTemplate
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin, UUIDMixin


# ── Enums ────────────────────────────────────────────────────────────────────


class AgentRoleType(str, enum.Enum):
    data_analyst = "data_analyst"
    software_engineer = "software_engineer"
    test_engineer = "test_engineer"
    business_analyst = "business_analyst"
    custom = "custom"


class AgentStatus(str, enum.Enum):
    draft = "draft"
    ready = "ready"
    running = "running"
    error = "error"
    disabled = "disabled"


# ── Models ───────────────────────────────────────────────────────────────────


class Agent(UUIDMixin, TimestampMixin, Base):
    """An individual AI assistant Agent configured by a user."""

    __tablename__ = "agents"
    __table_args__ = {"schema": "agents"}

    # Cross-schema reference — no FK constraint to identity.users
    user_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    role_type: Mapped[AgentRoleType] = mapped_column(
        Enum(AgentRoleType, name="agent_role_type", schema="agents"),
        nullable=False,
    )
    model_id: Mapped[str] = mapped_column(String(255), nullable=False)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False, default="")
    workload_identity_id: Mapped[str | None] = mapped_column(String(512), nullable=True)
    status: Mapped[AgentStatus] = mapped_column(
        Enum(AgentStatus, name="agent_status", schema="agents"),
        nullable=False,
        default=AgentStatus.draft,
    )

    # intra-schema relationships
    skill_bindings: Mapped[list[AgentSkillBinding]] = relationship(
        "AgentSkillBinding",
        back_populates="agent",
        cascade="all, delete-orphan",
    )
    tool_bindings: Mapped[list[AgentToolBinding]] = relationship(
        "AgentToolBinding",
        back_populates="agent",
        cascade="all, delete-orphan",
    )
    harness: Mapped[AgentHarness | None] = relationship(
        "AgentHarness",
        back_populates="agent",
        uselist=False,
        cascade="all, delete-orphan",
    )


class AgentSkillBinding(Base):
    """Association between an Agent and a Skill (cross-schema reference to skills.skills)."""

    __tablename__ = "agent_skill_bindings"
    __table_args__ = {"schema": "agents"}

    agent_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("agents.agents.id", ondelete="CASCADE"),
        primary_key=True,
    )
    # Cross-schema reference — no FK to skills.skills
    skill_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
    )
    bound_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # relationships
    agent: Mapped[Agent] = relationship("Agent", back_populates="skill_bindings")


class AgentToolBinding(Base):
    """Association between an Agent and a Tool (cross-schema reference to tools.tools)."""

    __tablename__ = "agent_tool_bindings"
    __table_args__ = {"schema": "agents"}

    agent_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("agents.agents.id", ondelete="CASCADE"),
        primary_key=True,
    )
    # Cross-schema reference — no FK to tools.tools
    tool_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
    )
    bound_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # relationships
    agent: Mapped[Agent] = relationship("Agent", back_populates="tool_bindings")


class AgentHarness(Base):
    """Per-agent harness configuration: I/O specs, timeouts, and behavioral boundaries."""

    __tablename__ = "agent_harnesses"
    __table_args__ = {"schema": "agents"}

    agent_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("agents.agents.id", ondelete="CASCADE"),
        primary_key=True,
    )
    input_spec: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    output_spec: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    tool_failure: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    timeout: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    boundaries: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    # relationships
    agent: Mapped[Agent] = relationship("Agent", back_populates="harness")


class AgentTemplate(UUIDMixin, TimestampMixin, Base):
    """Predefined role template for quick Agent creation."""

    __tablename__ = "agent_templates"
    __table_args__ = {"schema": "agents"}

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    role_type: Mapped[AgentRoleType] = mapped_column(
        Enum(AgentRoleType, name="agent_role_type", schema="agents", create_type=False),
        nullable=False,
    )
    default_system_prompt: Mapped[str] = mapped_column(Text, nullable=False, default="")
    recommended_skill_ids: Mapped[list] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)),
        nullable=False,
        default=list,
    )
    recommended_tools: Mapped[list] = mapped_column(
        ARRAY(Text),
        nullable=False,
        default=list,
    )
    default_harness: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
