"""
workspaces.py — ORM models for the ``workspaces`` PostgreSQL schema.

Entities: Workspace, WorkspaceMOB, WorkspaceMemoryConfig,
          WorkspaceValidationConfig, WorkspaceObservabilityConfig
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
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin, UUIDMixin


# ── Enums ────────────────────────────────────────────────────────────────────


class WorkspaceStatus(str, enum.Enum):
    active = "active"
    archived = "archived"


class ConcurrencyControl(str, enum.Enum):
    optimistic_locking = "optimistic_locking"
    version_number = "version_number"


class ValidationMode(str, enum.Enum):
    synchronous = "synchronous"
    asynchronous = "asynchronous"


class LogLevel(str, enum.Enum):
    debug = "debug"
    info = "info"
    warn = "warn"
    error = "error"


# ── Models ───────────────────────────────────────────────────────────────────


class Workspace(UUIDMixin, TimestampMixin, Base):
    """Top-level organizational container grouping MOBs and global resources."""

    __tablename__ = "workspaces"
    __table_args__ = {"schema": "workspaces"}

    # Cross-schema reference — no FK to identity.users
    user_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    business_scenario: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[WorkspaceStatus] = mapped_column(
        Enum(WorkspaceStatus, name="workspace_status", schema="workspaces"),
        nullable=False,
        default=WorkspaceStatus.active,
    )

    # intra-schema relationships
    workspace_mobs: Mapped[list[WorkspaceMOB]] = relationship(
        "WorkspaceMOB", back_populates="workspace", cascade="all, delete-orphan",
    )
    memory_config: Mapped[WorkspaceMemoryConfig | None] = relationship(
        "WorkspaceMemoryConfig",
        back_populates="workspace",
        uselist=False,
        cascade="all, delete-orphan",
    )
    validation_config: Mapped[WorkspaceValidationConfig | None] = relationship(
        "WorkspaceValidationConfig",
        back_populates="workspace",
        uselist=False,
        cascade="all, delete-orphan",
    )
    observability_config: Mapped[WorkspaceObservabilityConfig | None] = relationship(
        "WorkspaceObservabilityConfig",
        back_populates="workspace",
        uselist=False,
        cascade="all, delete-orphan",
    )
    expert_agent_config: Mapped[ExpertAgentConfig | None] = relationship(
        "ExpertAgentConfig",
        uselist=False,
        foreign_keys="ExpertAgentConfig.workspace_id",
        primaryjoin="Workspace.id == ExpertAgentConfig.workspace_id",
    )


class WorkspaceMOB(Base):
    """Association between a Workspace and a MOB (cross-schema reference to mobs.mobs)."""

    __tablename__ = "workspace_mobs"
    __table_args__ = {"schema": "workspaces"}

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("workspaces.workspaces.id", ondelete="CASCADE"),
        primary_key=True,
    )
    # Cross-schema reference — no FK to mobs.mobs
    mob_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
    )
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # relationships
    workspace: Mapped[Workspace] = relationship("Workspace", back_populates="workspace_mobs")


class WorkspaceMemoryConfig(Base):
    """Global cross-MOB memory settings for a Workspace."""

    __tablename__ = "workspace_memory_configs"
    __table_args__ = {"schema": "workspaces"}

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("workspaces.workspaces.id", ondelete="CASCADE"),
        primary_key=True,
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    max_capacity_tokens: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    concurrency_control: Mapped[ConcurrencyControl] = mapped_column(
        Enum(ConcurrencyControl, name="concurrency_control", schema="workspaces"),
        nullable=False,
        default=ConcurrencyControl.optimistic_locking,
    )

    # relationships
    workspace: Mapped[Workspace] = relationship("Workspace", back_populates="memory_config")


class WorkspaceValidationConfig(Base):
    """Model-validation / evaluation settings for a Workspace."""

    __tablename__ = "workspace_validation_configs"
    __table_args__ = {"schema": "workspaces"}

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("workspaces.workspaces.id", ondelete="CASCADE"),
        primary_key=True,
    )
    eval_model_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    eval_criteria: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    benchmark_dataset_s3_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    validation_rules: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    validation_mode: Mapped[ValidationMode] = mapped_column(
        Enum(ValidationMode, name="validation_mode", schema="workspaces"),
        nullable=False,
        default=ValidationMode.synchronous,
    )

    # relationships
    workspace: Mapped[Workspace] = relationship("Workspace", back_populates="validation_config")


class WorkspaceObservabilityConfig(Base):
    """Observability targets (metrics, logging, alerts, tracing) for a Workspace."""

    __tablename__ = "workspace_observability_configs"
    __table_args__ = {"schema": "workspaces"}

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("workspaces.workspaces.id", ondelete="CASCADE"),
        primary_key=True,
    )
    metrics_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    log_level: Mapped[LogLevel] = mapped_column(
        Enum(LogLevel, name="log_level", schema="workspaces"),
        nullable=False,
        default=LogLevel.info,
    )
    alert_rules: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    tracing_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cloudwatch_namespace: Mapped[str | None] = mapped_column(String(255), nullable=True)
    webhook_url: Mapped[str | None] = mapped_column(Text, nullable=True)

    # relationships
    workspace: Mapped[Workspace] = relationship("Workspace", back_populates="observability_config")


