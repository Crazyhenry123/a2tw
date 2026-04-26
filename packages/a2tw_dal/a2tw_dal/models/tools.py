"""
tools.py — ORM models for the ``tools`` PostgreSQL schema.

Entities: Tool, ToolVersion, ToolApproval
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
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


class ToolType(str, enum.Enum):
    api_call = "api_call"
    code_execution = "code_execution"
    data_query = "data_query"
    file_operation = "file_operation"
    composite = "composite"


class ToolSource(str, enum.Enum):
    system = "system"
    organization = "organization"
    user = "user"


class ToolSecurityLevel(str, enum.Enum):
    public = "public"
    internal = "internal"
    confidential = "confidential"


class ToolStatus(str, enum.Enum):
    draft = "draft"
    pending_approval = "pending_approval"
    approved = "approved"
    published = "published"
    delisted = "delisted"


class ToolApprovalStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    changes_requested = "changes_requested"


# ── Models ───────────────────────────────────────────────────────────────────


class Tool(UUIDMixin, TimestampMixin, Base):
    """A registered Tool in the marketplace (system, organization, or user-created)."""

    __tablename__ = "tools"
    __table_args__ = {"schema": "tools"}

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    tool_type: Mapped[ToolType] = mapped_column(
        Enum(ToolType, name="tool_type", schema="tools"),
        nullable=False,
    )
    source: Mapped[ToolSource] = mapped_column(
        Enum(ToolSource, name="tool_source", schema="tools"),
        nullable=False,
    )
    # Cross-schema reference — no FK to identity.users
    owner_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    scope: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    security_level: Mapped[ToolSecurityLevel] = mapped_column(
        Enum(ToolSecurityLevel, name="tool_security_level", schema="tools"),
        nullable=False,
        default=ToolSecurityLevel.internal,
    )
    status: Mapped[ToolStatus] = mapped_column(
        Enum(ToolStatus, name="tool_status", schema="tools"),
        nullable=False,
        default=ToolStatus.draft,
    )
    compatible_role_types: Mapped[list] = mapped_column(
        ARRAY(String(64)),
        nullable=False,
        default=list,
    )
    endpoint_config: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("tools.tool_versions.id", use_alter=True),
        nullable=True,
    )

    # relationships
    versions: Mapped[list[ToolVersion]] = relationship(
        "ToolVersion",
        back_populates="tool",
        foreign_keys="ToolVersion.tool_id",
        cascade="all, delete-orphan",
        order_by="ToolVersion.version_number",
    )
    current_version: Mapped[ToolVersion | None] = relationship(
        "ToolVersion",
        foreign_keys=[current_version_id],
        post_update=True,
        uselist=False,
    )
    approvals: Mapped[list[ToolApproval]] = relationship(
        "ToolApproval", back_populates="tool",
    )


class ToolVersion(UUIDMixin, Base):
    """Immutable version of a Tool definition, including schemas, test cases, and security scan results."""

    __tablename__ = "tool_versions"
    __table_args__ = {"schema": "tools"}

    tool_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("tools.tools.id", ondelete="CASCADE"),
        nullable=False,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    definition: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    input_schema: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    output_schema: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    test_cases: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    security_scan_result: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # relationships
    tool: Mapped[Tool] = relationship(
        "Tool",
        back_populates="versions",
        foreign_keys=[tool_id],
    )


class ToolApproval(UUIDMixin, Base):
    """Approval-workflow record for a Tool version submitted for review."""

    __tablename__ = "tool_approvals"
    __table_args__ = {"schema": "tools"}

    tool_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("tools.tools.id", ondelete="CASCADE"),
        nullable=False,
    )
    version_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("tools.tool_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Cross-schema references — no FK constraints
    submitted_by: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)

    status: Mapped[ToolApprovalStatus] = mapped_column(
        Enum(ToolApprovalStatus, name="approval_status", schema="tools"),
        nullable=False,
        default=ToolApprovalStatus.pending,
    )
    review_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    # relationships
    tool: Mapped[Tool] = relationship("Tool", back_populates="approvals")
    version: Mapped[ToolVersion] = relationship("ToolVersion")
