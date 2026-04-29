"""Package escalation inbox — Phase 5.1c.

When the repair agent hits findings it cannot resolve without human
help (unauthorized skill, dept_unknown, incomplete skill definition),
it opens an escalation via POST /package-escalations. Dept admins see
open escalations on GET / and resolve via PATCH /{id}/resolve.

Routes
------
- POST   /package-escalations           — open (agent or user)
- GET    /package-escalations/mine      — user sees escalations on their packages
- GET    /package-escalations           — admin queue (role_level <= 1)
- PATCH  /package-escalations/{id}/resolve  — admin decision
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_session

router = APIRouter(prefix="/package-escalations", tags=["package-escalations"])


_VALID_REASONS = {
    "not_approved",
    "not_live_in_dept",
    "incomplete_definition",
    "dept_unknown",
    "user_submitted",
    "other",
}


class EscalationCreate(BaseModel):
    pkg_id: str
    proposal_id: str
    workspace_id: str
    reason: str
    summary: str = Field(..., max_length=500)
    residual_findings: list[dict] = Field(default_factory=list)
    suggested_action: str = ""
    # Agent-opened escalations set this to False when called from the
    # repair loop; the "Escalate to admin" user button passes True.
    opened_by_agent: bool = True
    department: str | None = None


class EscalationResolve(BaseModel):
    status: str   # "resolved" | "dismissed" | "acknowledged"
    resolution_note: str | None = None


@router.post("", status_code=201)
async def create_escalation(
    body: EscalationCreate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Open a new escalation.

    Rejects the request if another ``open`` escalation already exists
    for the same (pkg_id, reason) pair — prevents the repair agent
    flooding the inbox if a rebuild re-trips the same finding.
    """
    if body.reason not in _VALID_REASONS:
        raise HTTPException(
            400, f"reason must be one of: {sorted(_VALID_REASONS)}",
        )

    # Resolve department from the workspace owner so admin-queue
    # filtering works even for agent-opened rows (the agent only
    # knows the pkg context). Fall back to the value the caller
    # supplied (user-submitted path).
    dept = body.department
    if not dept:
        r = await session.execute(text(
            "SELECT u.department FROM workspaces.workspaces w "
            "JOIN identity.users u ON u.id = w.user_id "
            "WHERE w.id = :ws"
        ), {"ws": body.workspace_id})
        row = r.mappings().first()
        if row:
            dept = row["department"]

    try:
        result = await session.execute(text(
            "INSERT INTO governance.package_escalations "
            "  (pkg_id, proposal_id, workspace_id, department, opened_by, "
            "   opened_by_agent, reason, summary, residual_findings, "
            "   suggested_action) "
            "VALUES (:pkg, :prop, :ws, :dept, :uid, :agent, :reason, "
            "        :summary, CAST(:findings AS jsonb), :action) "
            "RETURNING id, created_at"
        ), {
            "pkg": body.pkg_id,
            "prop": body.proposal_id,
            "ws": body.workspace_id,
            "dept": dept,
            "uid": user["id"],
            "agent": body.opened_by_agent,
            "reason": body.reason,
            "summary": body.summary,
            "findings": json.dumps(body.residual_findings),
            "action": body.suggested_action,
        })
    except Exception as e:
        await session.rollback()
        # UniqueViolation on the partial index means "already open for
        # this (pkg, reason)" — return the existing row instead of 409
        # so idempotent retries from the repair agent are cheap.
        if "uq_pkg_esc_open_one_per_pkg_reason" in str(e):
            existing = await session.execute(text(
                "SELECT id, created_at FROM governance.package_escalations "
                " WHERE pkg_id = :pkg AND reason = :reason AND status = 'open' "
                " LIMIT 1"
            ), {"pkg": body.pkg_id, "reason": body.reason})
            r = existing.mappings().first()
            if r:
                return {
                    "id": str(r["id"]),
                    "status": "open",
                    "already_open": True,
                    "created_at": r["created_at"].isoformat(),
                }
        raise

    row = result.mappings().first()
    await session.commit()
    return {
        "id": str(row["id"]),
        "status": "open",
        "already_open": False,
        "created_at": row["created_at"].isoformat(),
    }


@router.get("/mine")
async def list_my_escalations(
    status_filter: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """List escalations the caller opened (or that are for packages
    they own — via the workspace join)."""
    q = (
        "SELECT e.* FROM governance.package_escalations e "
        " JOIN workspaces.workspaces w ON w.id = e.workspace_id "
        " WHERE (e.opened_by = :uid OR w.user_id = :uid)"
    )
    params: dict = {"uid": user["id"], "offset": offset, "limit": limit}
    if status_filter:
        q += " AND e.status = :sf"
        params["sf"] = status_filter
    q += " ORDER BY e.created_at DESC OFFSET :offset LIMIT :limit"
    result = await session.execute(text(q), params)
    return [_row_to_dict(r) for r in result.mappings()]


@router.get("")
async def list_all_escalations(
    status_filter: str | None = None,
    department: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Admin inbox (role_level <= 1). Dept admins see their dept
    only unless they explicitly filter; superadmins see all."""
    if user["role_level"] > 1:
        raise HTTPException(403, "Admin access required")

    q = "SELECT * FROM governance.package_escalations"
    clauses: list[str] = []
    params: dict = {"offset": offset, "limit": limit}
    if user["role_level"] == 1 and not department:
        clauses.append("department = :udept")
        params["udept"] = user.get("department")
    elif department:
        clauses.append("department = :dept")
        params["dept"] = department
    if status_filter:
        clauses.append("status = :sf")
        params["sf"] = status_filter
    if clauses:
        q += " WHERE " + " AND ".join(clauses)
    q += " ORDER BY created_at DESC OFFSET :offset LIMIT :limit"
    result = await session.execute(text(q), params)
    return [_row_to_dict(r) for r in result.mappings()]


@router.patch("/{escalation_id}/resolve")
async def resolve_escalation(
    escalation_id: str,
    body: EscalationResolve,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    if user["role_level"] > 1:
        raise HTTPException(403, "Admin access required")
    if body.status not in ("resolved", "dismissed", "acknowledged"):
        raise HTTPException(
            400, "status must be 'resolved', 'dismissed', or 'acknowledged'",
        )

    result = await session.execute(text(
        "UPDATE governance.package_escalations "
        "   SET status = CAST(:status AS governance.escalation_status), "
        "       resolved_by = :uid, resolved_at = :rat, "
        "       resolution_note = :note, updated_at = NOW() "
        " WHERE id = :eid "
        " RETURNING id"
    ), {
        "eid": escalation_id,
        "status": body.status,
        "uid": user["id"],
        "rat": datetime.now(timezone.utc),
        "note": body.resolution_note,
    })
    if result.rowcount == 0:
        raise HTTPException(404, "Escalation not found")
    await session.commit()

    r = await session.execute(text(
        "SELECT * FROM governance.package_escalations WHERE id = :eid"
    ), {"eid": escalation_id})
    return _row_to_dict(r.mappings().first())


def _row_to_dict(r) -> dict:
    findings = r["residual_findings"]
    if isinstance(findings, str):
        findings = json.loads(findings)
    return {
        "id": str(r["id"]),
        "pkg_id": str(r["pkg_id"]),
        "proposal_id": str(r["proposal_id"]),
        "workspace_id": str(r["workspace_id"]),
        "department": r["department"],
        "opened_by": str(r["opened_by"]),
        "opened_by_agent": r["opened_by_agent"],
        "reason": r["reason"],
        "summary": r["summary"],
        "residual_findings": findings,
        "suggested_action": r["suggested_action"] or "",
        "status": r["status"],
        "resolved_by": str(r["resolved_by"]) if r["resolved_by"] else None,
        "resolved_at": r["resolved_at"].isoformat() if r["resolved_at"] else None,
        "resolution_note": r["resolution_note"],
        "created_at": r["created_at"].isoformat() if r["created_at"] else "",
        "updated_at": r["updated_at"].isoformat() if r["updated_at"] else "",
    }
