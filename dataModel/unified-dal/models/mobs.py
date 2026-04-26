"""
mobs.py — ORM models for the ``mobs`` PostgreSQL schema.

Entities: MOB, MOBMember, MOBKnowledgeBase, MOBMemoryConfig, MOBSandboxConfig, MOBHarness
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin, UUIDMixin


# ── Enums ────────────────────────────────────────────────────────────────────


class TopologyType(str, enum.Enum):
    serial_pipeline = "serial_pipeline"
    parallel = "parallel"
    supervisor_executor = "supervisor_executor"
    custom = "custom"


class MOBStatus(str, enum.Enum):
    draft = "draft"
    ready = "ready"
    active = "active"
    error = "error"


class KBAccessScope(str, enum.Enum):
    all_members = "all_members"
    specific_agents = "specific_agents"


class NetworkPolicy(str, enum.Enum):
    deny_all = "deny_all"
    allow_whitelisted = "allow_whitelisted"
    allow_all = "allow_all"


# ── Models ───────────────────────────────────────────────────────────────────


class MOB(UUIDMixin, TimestampMixin, Base):
    """Multi-agent Organization Block — a collaborative team of Agents."""

    __tablename__ = "mobs"
    __table_args__ = {"schema": "mobs"}

    # Cross-schema reference — no FK to identity.users
    user_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    target_task: Mapped[str] = mapped_column(Text, nullable=False, default="")
    topology_type: Mapped[TopologyType] = mapped_column(
        Enum(TopologyType, name="topology_type", schema="mobs"),
        nullable=False,
    )
    topology_config: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[MOBStatus] = mapped_column(
        Enum(MOBStatus, name="mob_status", schema="mobs"),
        nullable=False,
        default=MOBStatus.draft,
    )

    # intra-schema relationships
    members: Mapped[list[MOBMember]] = relationship(
        "MOBMember", back_populates="mob", cascade="all, delete-orphan",
    )
    knowledge_bases: Mapped[list[MOBKnowledgeBase]] = relationship(
        "MOBKnowledgeBase", back_populates="mob", cascade="all, delete-orphan",
    )
    memory_config: Mapped[MOBMemoryConfig | None] = relationship(
        "MOBMemoryConfig", back_populates="mob", uselist=False, cascade="all, delete-orphan",
    )
    sandbox_config: Mapped[MOBSandboxConfig | None] = relationship(
        "MOBSandboxConfig", back_populates="mob", uselist=False, cascade="all, delete-orphan",
    )
    harness: Mapped[MOBHarness | None] = relationship(
        "MOBHarness", back_populates="mob", uselist=False, cascade="all, delete-orphan",
    )


class MOBMember(Base):
    """Association between a MOB and an Agent, with role and ordering metadata."""

    __tablename__ = "mob_members"
    __table_args__ = {"schema": "mobs"}

    mob_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("mobs.mobs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    # Cross-schema reference — no FK to agents.agents
    agent_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
    )
    role_in_mob: Mapped[str | None] = mapped_column(String(128), nullable=True)
    execution_order: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # relationships
    mob: Mapped[MOB] = relationship("MOB", back_populates="members")


class MOBKnowledgeBase(Base):
    """Link between a MOB and a Knowledge Base resource, with access scope."""

    __tablename__ = "mob_knowledge_bases"
    __table_args__ = {"schema": "mobs"}

    mob_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("mobs.mobs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    # Cross-schema reference — no FK to knowledge base service
    knowledge_base_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
    )
    access_scope: Mapped[KBAccessScope] = mapped_column(
        Enum(KBAccessScope, name="kb_access_scope", schema="mobs"),
        nullable=False,
        default=KBAccessScope.all_members,
    )
    allowed_agent_ids: Mapped[list | None] = mapped_column(
        ARRAY(PG_UUID(as_uuid=True)),
        nullable=True,
    )

    # relationships
    mob: Mapped[MOB] = relationship("MOB", back_populates="knowledge_bases")


class MOBMemoryConfig(Base):
    """Memory settings for a MOB (short-term, long-term, shared blackboard)."""

    __tablename__ = "mob_memory_configs"
    __table_args__ = {"schema": "mobs"}

    mob_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("mobs.mobs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    short_term_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    long_term_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    shared_blackboard_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    max_capacity_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)

    # relationships
    mob: Mapped[MOB] = relationship("MOB", back_populates="memory_config")


class MOBSandboxConfig(Base):
    """Sandbox / resource limits for a MOB's runtime environment."""

    __tablename__ = "mob_sandbox_configs"
    __table_args__ = {"schema": "mobs"}

    mob_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("mobs.mobs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    tool_whitelist: Mapped[list] = mapped_column(
        ARRAY(String(255)),
        nullable=False,
        default=list,
    )
    cpu_limit: Mapped[str] = mapped_column(String(16), nullable=False, default="0.5")
    memory_limit_mb: Mapped[int] = mapped_column(Integer, nullable=False, default=512)
    execution_timeout_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=30000)
    network_policy: Mapped[NetworkPolicy] = mapped_column(
        Enum(NetworkPolicy, name="network_policy", schema="mobs"),
        nullable=False,
        default=NetworkPolicy.deny_all,
    )
    allowed_domains: Mapped[list | None] = mapped_column(
        ARRAY(String(255)),
        nullable=True,
    )
    filesystem_paths: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    # relationships
    mob: Mapped[MOB] = relationship("MOB", back_populates="sandbox_config")


class MOBHarness(Base):
    """Team-level harness: output validation, retry, escalation, and behavioral rules."""

    __tablename__ = "mob_harnesses"
    __table_args__ = {"schema": "mobs"}

    mob_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("mobs.mobs.id", ondelete="CASCADE"),
        primary_key=True,
    )
    output_validation_rules: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    retry_strategy: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    human_review_trigger: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    prohibited_actions: Mapped[list] = mapped_column(
        ARRAY(String(255)),
        nullable=False,
        default=list,
    )
    max_consecutive_errors: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    escalation_strategy: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    communication_format: Mapped[str] = mapped_column(String(64), nullable=False, default="json")
    deadlock_timeout_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=60000)

    # relationships
    mob: Mapped[MOB] = relationship("MOB", back_populates="harness")
