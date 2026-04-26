"""
governance.py — ORM models for the ``governance`` PostgreSQL schema.

Entities: IAMPolicyTemplate, ScanResult, ScanFinding, PermissionRequest, ComplianceScore
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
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


class FindingSeverity(str, enum.Enum):
    high = "high"
    medium = "medium"
    low = "low"
    compliant = "compliant"


class AlertStatus(str, enum.Enum):
    open = "open"
    acknowledged = "acknowledged"
    resolved = "resolved"
    dismissed = "dismissed"


class PermissionRequestStatus(str, enum.Enum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class ComplianceLabel(str, enum.Enum):
    excellent = "excellent"
    good = "good"
    needs_improvement = "needs_improvement"
    high_risk = "high_risk"


# ── Models ───────────────────────────────────────────────────────────────────


class IAMPolicyTemplate(UUIDMixin, TimestampMixin, Base):
    """Reusable AWS IAM policy template managed by admins."""

    __tablename__ = "iam_policy_templates"
    __table_args__ = {"schema": "governance"}

    name: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    policy_document: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Cross-schema reference — no FK constraint
    created_by: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)


class ScanResult(UUIDMixin, TimestampMixin, Base):
    """Security scan execution record (daily scheduled + ad-hoc)."""

    __tablename__ = "scan_results"
    __table_args__ = {"schema": "governance"}

    triggered_by: Mapped[str] = mapped_column(String(50), nullable=False, default="scheduled")
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    total_users: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_findings: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    high_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    medium_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    low_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    # relationships
    findings: Mapped[list[ScanFinding]] = relationship(
        "ScanFinding", back_populates="scan", cascade="all, delete-orphan",
    )
    compliance_scores: Mapped[list[ComplianceScore]] = relationship(
        "ComplianceScore", back_populates="scan", cascade="all, delete-orphan",
    )


class ScanFinding(UUIDMixin, TimestampMixin, Base):
    """Individual finding from a security scan."""

    __tablename__ = "scan_findings"
    __table_args__ = {"schema": "governance"}

    scan_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("governance.scan_results.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Cross-schema reference — no FK constraint
    user_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    rule_name: Mapped[str] = mapped_column(String(200), nullable=False)
    severity: Mapped[FindingSeverity] = mapped_column(
        Enum(FindingSeverity, name="finding_severity", schema="governance"),
        nullable=False,
    )
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    alert_status: Mapped[AlertStatus] = mapped_column(
        Enum(AlertStatus, name="alert_status", schema="governance"),
        nullable=False,
        default=AlertStatus.open,
    )

    # relationships
    scan: Mapped[ScanResult] = relationship("ScanResult", back_populates="findings")


class PermissionRequest(UUIDMixin, TimestampMixin, Base):
    """User-submitted request for expanded AWS permissions."""

    __tablename__ = "permission_requests"
    __table_args__ = {"schema": "governance"}

    # Cross-schema references — no FK constraints
    user_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    current_policy: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    requested_policy: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    justification: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[PermissionRequestStatus] = mapped_column(
        Enum(PermissionRequestStatus, name="permission_request_status", schema="governance"),
        nullable=False,
        default=PermissionRequestStatus.pending,
    )
    reviewer_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )


class ComplianceScore(UUIDMixin, TimestampMixin, Base):
    """Weighted compliance score computed per-user per-scan."""

    __tablename__ = "compliance_scores"
    __table_args__ = {"schema": "governance"}

    # Cross-schema reference — no FK constraint
    user_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    scan_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("governance.scan_results.id", ondelete="CASCADE"),
        nullable=False,
    )
    overall_score: Mapped[float] = mapped_column(Float, nullable=False)
    harness_completeness: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    guardrail_enablement: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    credential_compliance: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    incident_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    remediation_timeliness: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    label: Mapped[ComplianceLabel] = mapped_column(
        Enum(ComplianceLabel, name="compliance_label", schema="governance"),
        nullable=False,
        default=ComplianceLabel.needs_improvement,
    )
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # relationships
    scan: Mapped[ScanResult] = relationship("ScanResult", back_populates="compliance_scores")
