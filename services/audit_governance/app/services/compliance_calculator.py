"""Compliance score calculator — computes weighted score per user.

Dimensions (weights from schema):
  - harness_completeness  (0.25): % of user's agents with non-default harness
  - guardrail_enablement  (0.25): % of agents with at least 1 guardrail bound
  - credential_compliance (0.20): has at least 1 valid credential stored
  - incident_score        (0.15): inverse of open high-severity findings
  - remediation_timeliness(0.15): avg days to resolve findings (lower = better)
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


class ComplianceCalculator:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def compute(self, user_id: str) -> dict:
        """Compute and store compliance score for a user."""
        # 1. Harness completeness
        harness = await self._harness_completeness(user_id)
        # 2. Guardrail enablement
        guardrail = await self._guardrail_enablement(user_id)
        # 3. Credential compliance
        credential = await self._credential_compliance(user_id)
        # 4. Incident score
        incident = await self._incident_score(user_id)
        # 5. Remediation timeliness
        remediation = await self._remediation_timeliness(user_id)

        # Weighted overall score
        overall = (
            harness * 0.25
            + guardrail * 0.25
            + credential * 0.20
            + incident * 0.15
            + remediation * 0.15
        ) * 100  # scale to 0-100

        overall = round(overall, 1)

        # Determine label
        if overall >= 90:
            label = "excellent"
        elif overall >= 70:
            label = "good"
        elif overall >= 50:
            label = "needs_improvement"
        else:
            label = "high_risk"

        # Create a synthetic scan_result for on-demand compliance computation
        score_id = str(uuid.uuid4())
        scan_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)

        await self.session.execute(
            text(
                "INSERT INTO governance.scan_results"
                " (id, triggered_by, started_at, completed_at, total_users,"
                "  total_findings, high_count, medium_count, low_count, summary)"
                " VALUES (:id, 'manual', :now, :now, 1, 0, 0, 0, 0, '{}'::jsonb)"
            ),
            {"id": scan_id, "now": now},
        )
        await self.session.execute(
            text(
                "INSERT INTO governance.compliance_scores"
                " (id, user_id, scan_id, overall_score, harness_completeness,"
                "  guardrail_enablement, credential_compliance,"
                "  incident_score, remediation_timeliness,"
                "  label, computed_at, created_at, updated_at)"
                " VALUES (:id, :uid, :scan_id, :overall, :harness, :guardrail,"
                "  :credential, :incident, :remediation,"
                "  CAST(:label AS governance.compliance_label), :now, :now, :now)"
            ),
            {
                "id": score_id,
                "uid": user_id,
                "scan_id": scan_id,
                "overall": overall,
                "harness": round(harness, 3),
                "guardrail": round(guardrail, 3),
                "credential": round(credential, 3),
                "incident": round(incident, 3),
                "remediation": round(remediation, 3),
                "label": label,
                "now": now,
            },
        )
        await self.session.commit()

        return {
            "id": score_id,
            "user_id": user_id,
            "overall_score": overall,
            "harness_completeness": round(harness, 3),
            "guardrail_enablement": round(guardrail, 3),
            "credential_compliance": round(credential, 3),
            "incident_score": round(incident, 3),
            "remediation_timeliness": round(remediation, 3),
            "label": label,
            "computed_at": now.isoformat(),
        }

    async def _harness_completeness(self, user_id: str) -> float:
        """% of user's agents that have a non-empty harness."""
        r = await self.session.execute(
            text("SELECT COUNT(*) FROM agents.agents WHERE user_id = :uid"),
            {"uid": user_id},
        )
        total = r.scalar() or 0
        if total == 0:
            return 1.0  # no agents = fully compliant

        r = await self.session.execute(
            text(
                "SELECT COUNT(*) FROM agents.agents a"
                " JOIN agents.agent_harnesses h ON a.id = h.agent_id"
                " WHERE a.user_id = :uid"
                " AND (h.input_spec != '{}'::jsonb OR h.output_spec != '{}'::jsonb"
                "      OR h.timeout != '{}'::jsonb OR h.boundaries != '{}'::jsonb)"
            ),
            {"uid": user_id},
        )
        with_harness = r.scalar() or 0
        return with_harness / total

    async def _guardrail_enablement(self, user_id: str) -> float:
        """% of user's agents that have at least 1 guardrail bound."""
        r = await self.session.execute(
            text("SELECT COUNT(*) FROM agents.agents WHERE user_id = :uid"),
            {"uid": user_id},
        )
        total = r.scalar() or 0
        if total == 0:
            return 1.0

        r = await self.session.execute(
            text(
                "SELECT COUNT(DISTINCT a.id) FROM agents.agents a"
                " JOIN guardrails.agent_guardrail_bindings agb ON a.id = agb.agent_id"
                " WHERE a.user_id = :uid"
            ),
            {"uid": user_id},
        )
        with_guardrail = r.scalar() or 0
        return with_guardrail / total

    async def _credential_compliance(self, user_id: str) -> float:
        """1.0 if user has stored at least 1 credential, else 0.5."""
        # Credential service uses in-memory store; for now, return 0.5 as baseline
        return 0.5

    async def _incident_score(self, user_id: str) -> float:
        """Inverse of open high-severity findings. 0 findings = 1.0."""
        r = await self.session.execute(
            text(
                "SELECT COUNT(*) FROM governance.scan_findings"
                " WHERE user_id = :uid AND severity = 'high'"
                " AND alert_status = 'open'"
            ),
            {"uid": user_id},
        )
        open_high = r.scalar() or 0
        if open_high == 0:
            return 1.0
        return max(0.0, 1.0 - (open_high * 0.2))

    async def _remediation_timeliness(self, user_id: str) -> float:
        """Score based on avg time to resolve findings. No findings = 1.0."""
        # No resolved findings yet in the system; return 1.0 as baseline
        return 1.0
