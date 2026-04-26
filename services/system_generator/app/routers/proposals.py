"""Proposal routes."""
import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.permissions import require_write_permission

from app.dependencies import get_session, get_current_user
from app.schemas.proposals import ProposalResponse, ScanFinding
from app.services.proposal_builder import confirm_proposal, load_v2_from_row
from app.services.proposal_scanner import (
    has_critical,
    load_workspace_ctx_from_db,
    scan,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/proposals", tags=["proposals"])


async def _load_proposal_row(session: AsyncSession, proposal_id: str) -> dict | None:
    q = (
        "SELECT sp.id, sp.workspace_id, sp.session_id, sp.version, sp.system_type,"
        " sp.architecture, sp.orchestration_plan, sp.resource_estimate,"
        " sp.status, sp.created_at, sp.confirmed_at, gs.user_id AS session_user_id"
        " FROM generator.system_proposals sp"
        " JOIN generator.generation_sessions gs ON sp.session_id = gs.id"
        " WHERE sp.id = :id"
    )
    result = await session.execute(text(q), {"id": proposal_id})
    row = result.mappings().first()
    return dict(row) if row else None


def _ownership_ok(row: dict, user: dict) -> bool:
    return user["role_level"] <= 1 or str(row["session_user_id"]) == user["id"]


def _row_to_response(row: dict) -> dict:
    architecture = row["architecture"] if isinstance(row["architecture"], dict) else json.loads(row["architecture"])
    orchestration_plan = row["orchestration_plan"] if isinstance(row["orchestration_plan"], dict) else json.loads(row["orchestration_plan"])
    resource_estimate = row["resource_estimate"] if isinstance(row["resource_estimate"], dict) else json.loads(row["resource_estimate"])
    return {
        "id": str(row["id"]),
        "workspace_id": str(row["workspace_id"]),
        "session_id": str(row["session_id"]),
        "version": row["version"],
        "system_type": row["system_type"],
        "architecture": architecture,
        "orchestration_plan": orchestration_plan,
        "resource_estimate": resource_estimate,
        "status": row["status"],
        "created_at": row["created_at"],
        "confirmed_at": row.get("confirmed_at"),
    }


@router.get("/{proposal_id}", response_model=ProposalResponse)
async def get_proposal(
    proposal_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    row = await _load_proposal_row(session, proposal_id)
    if not row:
        raise HTTPException(status_code=404, detail="Proposal not found")

    if not _ownership_ok(row, user):
        raise HTTPException(status_code=404, detail="Proposal not found")

    return _row_to_response(row)


@router.post("/{proposal_id}/scan")
async def scan_proposal_route(
    proposal_id: str,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Run the pre-confirm scanner against a proposal and return findings."""
    row = await _load_proposal_row(session, proposal_id)
    if not row:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if not _ownership_ok(row, user):
        raise HTTPException(status_code=404, detail="Proposal not found")

    api_row = _row_to_response(row)
    v2 = load_v2_from_row(api_row)
    if v2 is None:
        raise HTTPException(status_code=400, detail="Proposal has no valid ProposalV2 payload")

    workspace_ctx = await load_workspace_ctx_from_db(
        session, str(row["workspace_id"]), str(row["session_user_id"])
    )
    findings = await scan(v2, workspace_ctx)
    return {
        "proposal_id": proposal_id,
        "has_critical": has_critical(findings),
        "findings": [f.model_dump() for f in findings],
    }


@router.post("/{proposal_id}/confirm", response_model=ProposalResponse)
async def confirm_proposal_route(
    proposal_id: str,
    force: bool = Query(False, description="Admin override to confirm despite critical findings"),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    require_write_permission(user, "generator", "create")
    row = await _load_proposal_row(session, proposal_id)
    if not row:
        raise HTTPException(status_code=404, detail="Proposal not found or already confirmed")
    if not _ownership_ok(row, user):
        raise HTTPException(status_code=404, detail="Proposal not found or already confirmed")

    # Run scanner first; block on CRITICAL findings unless force=true
    api_row = _row_to_response(row)
    v2 = load_v2_from_row(api_row)
    findings: list[ScanFinding] = []
    if v2 is not None:
        workspace_ctx = await load_workspace_ctx_from_db(
            session, str(row["workspace_id"]), str(row["session_user_id"])
        )
        findings = await scan(v2, workspace_ctx)
        if has_critical(findings):
            payload = {
                "proposal_id": proposal_id,
                "detail": "Proposal has CRITICAL findings; supply ?force=true to override.",
                "has_critical": True,
                "findings": [f.model_dump() for f in findings],
            }
            if not force:
                return JSONResponse(status_code=400, content=payload)
            # Force path: log the override decision but proceed.
            logger.warning(
                "Admin %s force-confirmed proposal %s with %d critical findings",
                user.get("id"), proposal_id,
                sum(1 for f in findings if f.severity == "critical"),
            )

    result = await confirm_proposal(session, proposal_id)
    if not result:
        raise HTTPException(status_code=404, detail="Proposal not found or already confirmed")

    # Echo findings even on success so UIs can surface non-critical warnings
    response = _row_to_response(dict(
        id=result["id"], workspace_id=result["workspace_id"], session_id=result["session_id"],
        version=result["version"], system_type=result["system_type"],
        architecture=result["architecture"], orchestration_plan=result["orchestration_plan"],
        resource_estimate=result["resource_estimate"], status=result["status"],
        created_at=result["created_at"], confirmed_at=result["confirmed_at"],
    ))
    return response
