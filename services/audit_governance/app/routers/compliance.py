"""Compliance score routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_session
from app.services.compliance_calculator import ComplianceCalculator

router = APIRouter(prefix="/compliance", tags=["compliance"])


@router.post("/compute/{user_id}")
async def compute_score(
    user_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    if user["role_level"] > 1:
        raise HTTPException(403, "Admin access required")
    calc = ComplianceCalculator(session)
    return await calc.compute(user_id)


@router.get("/scores/{user_id}")
async def get_score(
    user_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    # Users can see their own score; admins can see anyone's
    if user["role_level"] > 1 and user["id"] != user_id:
        raise HTTPException(403, "Access denied")

    result = await session.execute(
        text(
            "SELECT id, user_id, overall_score, harness_completeness,"
            " guardrail_enablement, credential_compliance,"
            " incident_score, remediation_timeliness,"
            " label, computed_at"
            " FROM governance.compliance_scores"
            " WHERE user_id = :uid"
            " ORDER BY computed_at DESC LIMIT 1"
        ),
        {"uid": user_id},
    )
    row = result.mappings().first()
    if not row:
        raise HTTPException(404, "No compliance score found. Run /compute first.")
    return {
        "id": str(row["id"]),
        "user_id": str(row["user_id"]),
        "overall_score": float(row["overall_score"]),
        "harness_completeness": float(row["harness_completeness"]),
        "guardrail_enablement": float(row["guardrail_enablement"]),
        "credential_compliance": float(row["credential_compliance"]),
        "incident_score": float(row["incident_score"]),
        "remediation_timeliness": float(row["remediation_timeliness"]),
        "label": row["label"],
        "computed_at": row["computed_at"].isoformat() if row["computed_at"] else "",
    }


@router.get("/scores")
async def list_scores(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    if user["role_level"] > 1:
        raise HTTPException(403, "Admin access required")

    result = await session.execute(
        text(
            "SELECT DISTINCT ON (user_id) id, user_id, overall_score, label, computed_at"
            " FROM governance.compliance_scores"
            " ORDER BY user_id, computed_at DESC"
            " OFFSET :offset LIMIT :limit"
        ),
        {"offset": offset, "limit": limit},
    )
    return [
        {
            "id": str(r["id"]),
            "user_id": str(r["user_id"]),
            "overall_score": float(r["overall_score"]),
            "label": r["label"],
            "computed_at": r["computed_at"].isoformat() if r["computed_at"] else "",
        }
        for r in result.mappings()
    ]
