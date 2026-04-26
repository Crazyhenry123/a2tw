"""
identity.py — ORM models for the ``identity`` PostgreSQL schema.

Entities: User, Role, QuotaTemplate, QuotaUsage
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin, UUIDMixin


# ── Enums ────────────────────────────────────────────────────────────────────


class UserStatus(str, enum.Enum):
    active = "active"
    suspended = "suspended"
    deactivated = "deactivated"


class ResourceType(str, enum.Enum):
    workspaces = "workspaces"
    mobs_per_workspace = "mobs_per_workspace"
    agents = "agents"
    deployed_systems = "deployed_systems"
    monthly_tokens = "monthly_tokens"
    storage_bytes = "storage_bytes"


# ── Models ───────────────────────────────────────────────────────────────────


class QuotaTemplate(UUIDMixin, TimestampMixin, Base):
    """Resource quota template that can be linked to a Role."""

    __tablename__ = "quota_templates"
    __table_args__ = {"schema": "identity"}

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    max_workspaces: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_mobs_per_workspace: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_agents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_deployed_systems: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    monthly_token_limit: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    storage_limit_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)

    # back-ref
    roles: Mapped[list[Role]] = relationship("Role", back_populates="quota_template")


class Role(UUIDMixin, TimestampMixin, Base):
    """RBAC role with hierarchical level and JSONB permission set."""

    __tablename__ = "roles"
    __table_args__ = (
        UniqueConstraint("name", name="uq_roles_name"),
        {"schema": "identity"},
    )

    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    level: Mapped[int] = mapped_column(Integer, nullable=False)
    permissions: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    quota_template_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("identity.quota_templates.id"),
        nullable=True,
    )
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # relationships
    quota_template: Mapped[QuotaTemplate | None] = relationship(
        "QuotaTemplate", back_populates="roles", lazy="selectin",
    )
    users: Mapped[list[User]] = relationship("User", back_populates="role")


class User(UUIDMixin, TimestampMixin, Base):
    """Platform user, authenticated via Cognito / SSO."""

    __tablename__ = "users"
    __table_args__ = {"schema": "identity"}

    cognito_sub: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    avatar_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    department: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    job_title: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    role_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("identity.roles.id"),
        nullable=False,
    )
    status: Mapped[UserStatus] = mapped_column(
        Enum(UserStatus, name="user_status", schema="identity"),
        nullable=False,
        default=UserStatus.active,
    )

    # relationships
    role: Mapped[Role] = relationship("Role", back_populates="users", lazy="selectin")
    quota_usages: Mapped[list[QuotaUsage]] = relationship(
        "QuotaUsage", back_populates="user",
    )


class QuotaUsage(Base):
    """Per-resource-type usage counter for a given user and billing period."""

    __tablename__ = "quota_usages"
    __table_args__ = {"schema": "identity"}

    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("identity.users.id"),
        primary_key=True,
    )
    resource_type: Mapped[ResourceType] = mapped_column(
        Enum(ResourceType, name="resource_type", schema="identity"),
        primary_key=True,
    )
    current_usage: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)

    # relationships
    user: Mapped[User] = relationship("User", back_populates="quota_usages")
