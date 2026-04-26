"""
skills.py — ORM models for the ``skills`` PostgreSQL schema.

Entities: Skill, SkillVersion, SkillApproval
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


class SkillType(str, enum.Enum):
    tool_invocation = "tool_invocation"
    knowledge_retrieval = "knowledge_retrieval"
    code_execution = "code_execution"
    composite = "composite"


class SkillSource(str, enum.Enum):
    system = "system"
    organization = "organization"
    user = "user"


class SecurityLevel(str, enum.Enum):
    public = "public"
    internal = "internal"
    confidential = "confidential"


class SkillStatus(str, enum.Enum):
    draft = "draft"
    pending_approval = "pending_approval"
    approved = "approved"
    published = "published"
    delisted = "delisted"


class ApprovalStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    changes_requested = "changes_requested"


# ── Models ───────────────────────────────────────────────────────────────────


class Skill(UUIDMixin, TimestampMixin, Base):
    """A registered Skill in the marketplace (system, organization, or user-created)."""

    __tablename__ = "skills"
    __table_args__ = {"schema": "skills"}

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    skill_type: Mapped[SkillType] = mapped_column(
        Enum(SkillType, name="skill_type", schema="skills"),
        nullable=False,
    )
    source: Mapped[SkillSource] = mapped_column(
        Enum(SkillSource, name="skill_source", schema="skills"),
        nullable=False,
    )
    # Cross-schema reference — no FK to identity.users
    owner_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    scope: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    security_level: Mapped[SecurityLevel] = mapped_column(
        Enum(SecurityLevel, name="security_level", schema="skills"),
        nullable=False,
        default=SecurityLevel.internal,
    )
    status: Mapped[SkillStatus] = mapped_column(
        Enum(SkillStatus, name="skill_status", schema="skills"),
        nullable=False,
        default=SkillStatus.draft,
    )
    compatible_role_types: Mapped[list] = mapped_column(
        ARRAY(String(64)),
        nullable=False,
        default=list,
    )
    current_version_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("skills.skill_versions.id", use_alter=True),
        nullable=True,
    )

    # relationships
    versions: Mapped[list[SkillVersion]] = relationship(
        "SkillVersion",
        back_populates="skill",
        foreign_keys="SkillVersion.skill_id",
        cascade="all, delete-orphan",
        order_by="SkillVersion.version_number",
    )
    current_version: Mapped[SkillVersion | None] = relationship(
        "SkillVersion",
        foreign_keys=[current_version_id],
        post_update=True,
        uselist=False,
    )
    approvals: Mapped[list[SkillApproval]] = relationship(
        "SkillApproval", back_populates="skill",
    )


class SkillVersion(UUIDMixin, Base):
    """Immutable version of a Skill definition, including code, schemas, and security scan results."""

    __tablename__ = "skill_versions"
    __table_args__ = {"schema": "skills"}

    skill_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("skills.skills.id", ondelete="CASCADE"),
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
    skill: Mapped[Skill] = relationship(
        "Skill",
        back_populates="versions",
        foreign_keys=[skill_id],
    )


class SkillApproval(UUIDMixin, Base):
    """Approval-workflow record for a Skill version submitted for review."""

    __tablename__ = "skill_approvals"
    __table_args__ = {"schema": "skills"}

    skill_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("skills.skills.id", ondelete="CASCADE"),
        nullable=False,
    )
    version_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("skills.skill_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Cross-schema references — no FK constraints
    submitted_by: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)

    status: Mapped[ApprovalStatus] = mapped_column(
        Enum(ApprovalStatus, name="approval_status", schema="skills"),
        nullable=False,
        default=ApprovalStatus.pending,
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
    skill: Mapped[Skill] = relationship("Skill", back_populates="approvals")
    version: Mapped[SkillVersion] = relationship("SkillVersion")
