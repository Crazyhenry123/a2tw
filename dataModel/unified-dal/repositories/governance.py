"""
Repositories for the ``governance`` schema.

Covers: IAMPolicyTemplate, ScanResult, ScanFinding,
PermissionRequest, ComplianceScore.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..base import BaseRepository
from ..models.governance import (
    ComplianceScore,
    IAMPolicyTemplate,
    PermissionRequest,
    ScanFinding,
    ScanResult,
)


# ---------------------------------------------------------------------------
# IAMPolicyTemplate
# ---------------------------------------------------------------------------

class IAMPolicyTemplateRepository(BaseRepository[IAMPolicyTemplate]):
    """Queries against the ``governance.iam_policy_templates`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, IAMPolicyTemplate)

    async def get_all(self) -> list[IAMPolicyTemplate]:
        stmt = select(IAMPolicyTemplate).order_by(IAMPolicyTemplate.name)
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_system_defaults(self) -> list[IAMPolicyTemplate]:
        """Return templates flagged as system-provided defaults."""
        stmt = (
            select(IAMPolicyTemplate)
            .where(IAMPolicyTemplate.is_system.is_(True))
            .order_by(IAMPolicyTemplate.name)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_by_target_role(self, role_type: str) -> list[IAMPolicyTemplate]:
        """Return templates whose policy_document targets a given role type.

        Uses JSONB containment to search within the policy_document.
        """
        stmt = (
            select(IAMPolicyTemplate)
            .where(
                IAMPolicyTemplate.policy_document.contains(
                    {"target_role_types": [role_type]}
                )
            )
            .order_by(IAMPolicyTemplate.name)
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_by_department(self, department: str) -> list[IAMPolicyTemplate]:
        """Return templates whose policy_document targets a given department.

        Uses JSONB containment to search within the policy_document.
        """
        stmt = (
            select(IAMPolicyTemplate)
            .where(
                IAMPolicyTemplate.policy_document.contains(
                    {"target_departments": [department]}
                )
            )
            .order_by(IAMPolicyTemplate.name)
        )
        return list((await self._session.execute(stmt)).scalars().all())


# ---------------------------------------------------------------------------
# ScanResult
# ---------------------------------------------------------------------------

class ScanResultRepository(BaseRepository[ScanResult]):
    """Queries against the ``governance.scan_results`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, ScanResult)

    async def get_latest(self) -> ScanResult | None:
        """Return the most recent scan result."""
        stmt = (
            select(ScanResult)
            .order_by(ScanResult.started_at.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def get_by_id(self, scan_id: UUID) -> ScanResult | None:
        stmt = select(ScanResult).where(ScanResult.id == scan_id)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def create_result(self, data: dict) -> ScanResult:
        result = ScanResult(**data)
        self._session.add(result)
        await self._session.flush()
        return result


# ---------------------------------------------------------------------------
# ScanFinding
# ---------------------------------------------------------------------------

class ScanFindingRepository(BaseRepository[ScanFinding]):
    """Queries against the ``governance.scan_findings`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, ScanFinding)

    async def get_by_scan(self, scan_id: UUID) -> list[ScanFinding]:
        """Return all findings for a given scan."""
        stmt = (
            select(ScanFinding)
            .where(ScanFinding.scan_id == scan_id)
            .order_by(ScanFinding.created_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_by_user(self, user_id: UUID) -> list[ScanFinding]:
        """Return all findings for a given user."""
        stmt = (
            select(ScanFinding)
            .where(ScanFinding.user_id == user_id)
            .order_by(ScanFinding.created_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_open_high_severity(self) -> list[ScanFinding]:
        """Return all open findings with high severity (security dashboard)."""
        stmt = (
            select(ScanFinding)
            .where(
                ScanFinding.severity == "high",
                ScanFinding.alert_status == "open",
            )
            .order_by(ScanFinding.created_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def update_alert_status(
        self,
        finding_id: UUID,
        status: str,
        resolved_by: UUID | None = None,
    ) -> None:
        """Update the alert status of a finding."""
        values: dict = {"alert_status": status}
        if status == "resolved" and resolved_by is not None:
            values["resolved_by"] = resolved_by
        stmt = (
            update(ScanFinding)
            .where(ScanFinding.id == finding_id)
            .values(**values)
        )
        await self._session.execute(stmt)


# ---------------------------------------------------------------------------
# PermissionRequest
# ---------------------------------------------------------------------------

class PermissionRequestRepository(BaseRepository[PermissionRequest]):
    """Queries against the ``governance.permission_requests`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, PermissionRequest)

    async def get_pending(self) -> list[PermissionRequest]:
        stmt = (
            select(PermissionRequest)
            .where(PermissionRequest.status == "pending")
            .order_by(PermissionRequest.created_at.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_by_user(self, user_id: UUID) -> list[PermissionRequest]:
        stmt = (
            select(PermissionRequest)
            .where(PermissionRequest.user_id == user_id)
            .order_by(PermissionRequest.created_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def create_request(self, data: dict) -> PermissionRequest:
        request = PermissionRequest(**data)
        self._session.add(request)
        await self._session.flush()
        return request

    async def update_decision(
        self,
        request_id: UUID,
        status: str,
        reviewer_id: UUID,
        comment: str | None = None,
    ) -> None:
        """Record an admin's approval / rejection decision."""
        stmt = (
            update(PermissionRequest)
            .where(PermissionRequest.id == request_id)
            .values(
                status=status,
                reviewer_id=reviewer_id,
                review_comment=comment,
                reviewed_at=datetime.now(timezone.utc),
            )
        )
        await self._session.execute(stmt)


# ---------------------------------------------------------------------------
# ComplianceScore
# ---------------------------------------------------------------------------

class ComplianceScoreRepository(BaseRepository[ComplianceScore]):
    """Queries against the ``governance.compliance_scores`` table."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session, ComplianceScore)

    async def get_by_user(self, user_id: UUID) -> list[ComplianceScore]:
        """Return all compliance scores for a user, most recent first."""
        stmt = (
            select(ComplianceScore)
            .where(ComplianceScore.user_id == user_id)
            .order_by(ComplianceScore.computed_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_by_department(self, department: str) -> list[ComplianceScore]:
        """Return compliance scores for users in a department.

        Note: department filtering requires a cross-schema join with
        identity.users at the service layer. This method returns all scores
        and the service layer should filter by department.
        """
        stmt = (
            select(ComplianceScore)
            .order_by(ComplianceScore.computed_at.desc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def get_below_threshold(self, threshold: float) -> list[ComplianceScore]:
        """Return compliance scores below a given overall_score threshold."""
        stmt = (
            select(ComplianceScore)
            .where(ComplianceScore.overall_score < threshold)
            .order_by(ComplianceScore.overall_score.asc())
        )
        return list((await self._session.execute(stmt)).scalars().all())

    async def upsert_score(self, data: dict) -> ComplianceScore:
        """Insert or update the compliance score for a user+scan combination."""
        user_id = data["user_id"]
        scan_id = data["scan_id"]

        stmt = select(ComplianceScore).where(
            ComplianceScore.user_id == user_id,
            ComplianceScore.scan_id == scan_id,
        )
        existing = (await self._session.execute(stmt)).scalar_one_or_none()

        if existing is not None:
            for key, value in data.items():
                setattr(existing, key, value)
            await self._session.flush()
            return existing

        score = ComplianceScore(**data)
        self._session.add(score)
        await self._session.flush()
        return score
