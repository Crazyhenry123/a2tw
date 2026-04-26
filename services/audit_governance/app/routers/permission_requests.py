"""Permission request CRUD routes."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_session

router = APIRouter(prefix="/permission-requests", tags=["permission-requests"])


class PermissionRequestCreate(BaseModel):
    requested_policy: dict
    justification: str


class PermissionRequestDecision(BaseModel):
    status: str  # "approved" or "rejected"
    review_comment: str | None = None


@router.post("", status_code=201)
async def create_request(
    body: PermissionRequestCreate,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    result = await session.execute(
        text(
            "INSERT INTO governance.permission_requests"
            " (user_id, current_policy, requested_policy, justification, status)"
            " VALUES (:uid, '{}'::jsonb, CAST(:req AS jsonb), :just, 'pending')"
            " RETURNING id, created_at"
        ),
        {
            "uid": user["id"],
            "req": __import__("json").dumps(body.requested_policy),
            "just": body.justification,
        },
    )
    row = result.mappings().first()
    await session.commit()
    return {
        "id": str(row["id"]),
        "user_id": user["id"],
        "status": "pending",
        "justification": body.justification,
        "created_at": row["created_at"].isoformat(),
    }


@router.get("/mine")
async def list_my_requests(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    result = await session.execute(
        text(
            "SELECT id, user_id, requested_policy, justification, status,"
            " reviewer_id, review_comment, reviewed_at, created_at"
            " FROM governance.permission_requests WHERE user_id = :uid"
            " ORDER BY created_at DESC OFFSET :offset LIMIT :limit"
        ),
        {"uid": user["id"], "offset": offset, "limit": limit},
    )
    return [_row_to_dict(r) for r in result.mappings()]


@router.get("")
async def list_all_requests(
    status_filter: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    if user["role_level"] > 1:
        raise HTTPException(403, "Admin access required")

    q = (
        "SELECT id, user_id, requested_policy, justification, status,"
        " reviewer_id, review_comment, reviewed_at, created_at"
        " FROM governance.permission_requests"
    )
    params: dict = {"offset": offset, "limit": limit}
    if status_filter:
        q += " WHERE status = :sf"
        params["sf"] = status_filter
    q += " ORDER BY created_at DESC OFFSET :offset LIMIT :limit"

    result = await session.execute(text(q), params)
    return [_row_to_dict(r) for r in result.mappings()]


@router.patch("/{request_id}/decide")
async def decide_request(
    request_id: str,
    body: PermissionRequestDecision,
    session: AsyncSession = Depends(get_session),
    user: dict = Depends(get_current_user),
):
    if user["role_level"] > 1:
        raise HTTPException(403, "Admin access required")
    if body.status not in ("approved", "rejected"):
        raise HTTPException(400, "Status must be 'approved' or 'rejected'")

    result = await session.execute(
        text(
            "UPDATE governance.permission_requests"
            " SET status = :status, reviewer_id = :reviewer,"
            "     review_comment = :comment, reviewed_at = :rat,"
            "     updated_at = NOW()"
            " WHERE id = :rid"
            " RETURNING id"
        ),
        {
            "rid": request_id,
            "status": body.status,
            "reviewer": user["id"],
            "comment": body.review_comment,
            "rat": datetime.now(timezone.utc),
        },
    )
    if result.rowcount == 0:
        raise HTTPException(404, "Permission request not found")
    await session.commit()

    # Fetch updated
    r = await session.execute(
        text(
            "SELECT id, user_id, requested_policy, justification, status,"
            " reviewer_id, review_comment, reviewed_at, created_at"
            " FROM governance.permission_requests WHERE id = :rid"
        ),
        {"rid": request_id},
    )
    return _row_to_dict(r.mappings().first())


def _row_to_dict(r) -> dict:
    import json
    rp = r["requested_policy"]
    if isinstance(rp, str):
        rp = json.loads(rp)
    return {
        "id": str(r["id"]),
        "user_id": str(r["user_id"]),
        "requested_policy": rp,
        "justification": r["justification"] or "",
        "status": r["status"],
        "reviewer_id": str(r["reviewer_id"]) if r["reviewer_id"] else None,
        "review_comment": r["review_comment"],
        "reviewed_at": r["reviewed_at"].isoformat() if r["reviewed_at"] else None,
        "created_at": r["created_at"].isoformat() if r["created_at"] else "",
    }
