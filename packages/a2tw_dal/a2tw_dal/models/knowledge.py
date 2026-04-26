"""
knowledge.py — ORM models for the ``knowledge`` PostgreSQL schema.

Entities: KnowledgeBase
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    Enum,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, TimestampMixin, UUIDMixin


# ── Enums ────────────────────────────────────────────────────────────────────


class KnowledgeBaseStatus(str, enum.Enum):
    draft = "draft"
    indexing = "indexing"
    ready = "ready"
    error = "error"
    published = "published"


class KBOwnerType(str, enum.Enum):
    user = "user"
    organization = "organization"


class KBSourceType(str, enum.Enum):
    s3_path = "s3_path"
    manual_upload = "manual_upload"
    bedrock_kb = "bedrock_kb"


# ── Models ───────────────────────────────────────────────────────────────────


class KnowledgeBase(UUIDMixin, TimestampMixin, Base):
    """Knowledge base definition for RAG retrieval."""

    __tablename__ = "knowledge_bases"
    __table_args__ = {"schema": "knowledge"}

    # Cross-schema reference — no FK constraint
    owner_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    owner_type: Mapped[KBOwnerType] = mapped_column(
        Enum(KBOwnerType, name="kb_owner_type", schema="knowledge"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    source_type: Mapped[KBSourceType] = mapped_column(
        Enum(KBSourceType, name="kb_source_type", schema="knowledge"),
        nullable=False,
    )
    source_config: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    scope: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    status: Mapped[KnowledgeBaseStatus] = mapped_column(
        Enum(KnowledgeBaseStatus, name="knowledge_base_status", schema="knowledge"),
        nullable=False,
        default=KnowledgeBaseStatus.draft,
    )
    document_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    bedrock_kb_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_indexed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
