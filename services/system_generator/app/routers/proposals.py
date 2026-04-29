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


@router.get("")
async def list_workspace_proposals(
    workspace_id: str = Query(..., description="Workspace UUID"),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """List every proposal for a workspace, newest-first.

    Lightweight summary only — full architecture + orchestration plan
    are intentionally NOT in the response. The UI renders these as a
    history table; ``GET /proposals/{id}`` returns the full payload
    when the user clicks into one. This keeps the list small even on
    long-running workspaces.

    Ownership: level <= 1 sees every proposal; users see only the
    ones whose session they own.
    """
    where = "sp.workspace_id = :wid"
    params: dict = {"wid": workspace_id}
    if user["role_level"] > 1:
        where += " AND gs.user_id = :uid"
        params["uid"] = user["id"]
    q = (
        "SELECT sp.id::text AS id, sp.workspace_id::text AS workspace_id, "
        "       sp.session_id::text AS session_id, sp.version, "
        "       sp.system_type, sp.status::text AS status, "
        "       sp.created_at, sp.confirmed_at, "
        "       COALESCE(sp.architecture->>'description', "
        "                sp.architecture->>'system_type') AS summary "
        "  FROM generator.system_proposals sp "
        "  JOIN generator.generation_sessions gs ON sp.session_id = gs.id "
        " WHERE " + where +
        " ORDER BY sp.created_at DESC LIMIT 50"
    )
    rows = (await session.execute(text(q), params)).mappings().all()
    return [
        {
            "id": r["id"],
            "workspace_id": r["workspace_id"],
            "session_id": r["session_id"],
            "version": r["version"],
            "system_type": r["system_type"],
            "status": r["status"],
            "summary": r["summary"],
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
            "confirmed_at": (
                r["confirmed_at"].isoformat() if r["confirmed_at"] else None
            ),
        }
        for r in rows
    ]


@router.put("/{proposal_id}")
async def update_proposal(
    proposal_id: str,
    body: dict,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    """Persist an edited ProposalV2 body.

    The editor autosaves on every keystroke + flushes on Confirm. The
    body is a ProposalV2 dict; we store it whole in the ``architecture``
    JSONB column (same place ``load_v2_from_row`` reads from) and
    mirror ``topology`` + ``orchestration_plan`` side fields so legacy
    readers still work.

    If the proposal is ``confirmed`` and the edit touches anything
    meaningful, flip it back to ``draft`` so a re-confirm is required
    before the package can rebuild (mirrors the PackageReviewPage
    "editing a signed file reverts to built" invariant).
    """
    require_write_permission(user, "generator", "create")
    row = await _load_proposal_row(session, proposal_id)
    if not row:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if not _ownership_ok(row, user):
        raise HTTPException(status_code=404, detail="Proposal not found")

    # Accept a top-level ProposalV2 body. Frontend always sends the
    # whole object; we validate minimal structure and let the scanner
    # catch semantic issues at confirm time.
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="Body must be a JSON object.")
    architecture = dict(body)
    # Pin internal identifiers — the client can't rename a proposal
    # by sneaking alternate ids into the body.
    architecture["id"] = str(row["id"])
    architecture["workspace_id"] = str(row["workspace_id"])
    architecture["session_id"] = str(row["session_id"])

    topology = architecture.get("topology") or {}
    orchestration_plan = {
        "flow": (topology.get("connections") or []),
        "entry_point": topology.get("entry_agent"),
        "max_iterations": architecture.get("max_iterations", 5),
    }
    resource_estimate = architecture.get("resource_estimate") or row["resource_estimate"] or {}
    # generator.system_type is a Postgres ENUM with only three values
    # (multi_agent, workflow, hybrid). The v2 proposal's free-form
    # system_type string (e.g. "SOP-to-SaaS Generator — ...") lives
    # inside the architecture JSONB; the column column gets the
    # collapsed enum. Mirrors _infer_enum_system_type in proposal_builder.
    v2_system_type = (architecture.get("system_type") or "").lower()
    if "workflow" in v2_system_type:
        system_type_enum = "workflow"
    elif "hybrid" in v2_system_type:
        system_type_enum = "hybrid"
    else:
        system_type_enum = "multi_agent"

    # Revert to draft when editing a confirmed proposal — forces a
    # re-confirm so the package rebuild has fresh content.
    new_status = row["status"]
    if new_status == "confirmed":
        new_status = "draft"

    await session.execute(text(
        "UPDATE generator.system_proposals "
        "   SET architecture = CAST(:arch AS jsonb), "
        "       orchestration_plan = CAST(:op AS jsonb), "
        "       resource_estimate = CAST(:re AS jsonb), "
        "       system_type = CAST(:st AS generator.system_type), "
        "       status = CAST(:status AS generator.proposal_status) "
        " WHERE id = :id"
    ), {
        "arch": json.dumps(architecture),
        "op": json.dumps(orchestration_plan),
        "re": json.dumps(resource_estimate),
        "st": system_type_enum,
        "status": new_status,
        "id": proposal_id,
    })
    await session.commit()

    updated_row = await _load_proposal_row(session, proposal_id)
    if updated_row is None:
        # Shouldn't happen — row exists since we just updated it — but
        # fail explicit instead of returning None.
        raise HTTPException(status_code=500, detail="Update row vanished.")
    return _row_to_response(updated_row)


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
