"""Global-admin approval queue for dept-authored tools.

Global admin role = approval only. This router exposes:
  GET  /admin/dept-tool-approvals           — pending / all queue
  POST /admin/dept-tool-approvals/{id}/approve
  POST /admin/dept-tool-approvals/{id}/reject
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from a2tw_common.dependencies import require_global_admin
from app.dependencies import get_session

router = APIRouter(prefix="/admin/dept-tool-approvals", tags=["admin-approvals"])


class ReviewBody(BaseModel):
    comment: str | None = None


@router.get("")
async def list_approval_requests(
    status_filter: str = Query("pending", alias="status"),
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    result = await session.execute(
        text(
            "SELECT ar.id, ar.department_tool_id, ar.requested_by, ar.reason,"
            " ar.submission_notes, ar.status, ar.reviewer_id, ar.review_comment,"
            " ar.created_at, ar.reviewed_at,"
            " dt.department, dt.tool_name, dt.display_name, dt.description,"
            " dt.implementation_type, dt.lambda_arn, dt.lambda_source_s3_key,"
            " dt.input_schema, dt.output_schema, dt.status AS tool_status"
            " FROM governance.dept_tool_approval_requests ar"
            " JOIN governance.department_tools dt ON dt.id = ar.department_tool_id"
            " WHERE (:status = 'all' OR ar.status = :status)"
            " ORDER BY ar.created_at DESC"
        ),
        {"status": status_filter},
    )
    return [
        {
            "request_id": str(r["id"]),
            "tool": {
                "id": str(r["department_tool_id"]),
                "department": r["department"],
                "tool_name": r["tool_name"],
                "display_name": r["display_name"],
                "description": r["description"],
                "implementation_type": r["implementation_type"],
                "lambda_arn": r["lambda_arn"],
                "lambda_source_s3_key": r["lambda_source_s3_key"],
                "input_schema": r["input_schema"],
                "output_schema": r["output_schema"],
                "status": r["tool_status"],
            },
            "requested_by": str(r["requested_by"]),
            "reason": r["reason"],
            "submission_notes": r["submission_notes"],
            "status": r["status"],
            "review_comment": r["review_comment"],
            "reviewer_id": str(r["reviewer_id"]) if r["reviewer_id"] else None,
            "created_at": r["created_at"].isoformat() if r["created_at"] else None,
            "reviewed_at": r["reviewed_at"].isoformat() if r["reviewed_at"] else None,
        }
        for r in result.mappings()
    ]


@router.post("/{request_id}/approve")
async def approve_request(
    request_id: str,
    body: ReviewBody | None = None,
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    r = await session.execute(
        text(
            "SELECT id, department_tool_id, status, scan_result"
            " FROM governance.dept_tool_approval_requests WHERE id = :id"
        ),
        {"id": request_id},
    )
    row = r.mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Approval request not found")
    if row["status"] != "pending":
        raise HTTPException(status_code=409, detail=f"Request already {row['status']}")

    # Security H3: require a scan present AND overall in ('pass','warn').
    # Explicit allowlist closes the bypass where scan_result is a dict that
    # simply lacks the 'overall' key or contains an unknown value.
    scan = row["scan_result"]
    overall = (scan or {}).get("overall") if isinstance(scan, dict) else None
    if overall not in ("pass", "warn"):
        raise HTTPException(
            status_code=409,
            detail=(
                "Cannot approve: pre-approval scan is missing, failed, or "
                "has no valid 'overall' verdict"
            ),
        )

    # M5: both UPDATEs run in the same transaction; a single commit means a
    # partial failure rolls back both.
    try:
        await session.execute(
            text(
                "UPDATE governance.dept_tool_approval_requests"
                " SET status = 'approved', reviewer_id = :rev,"
                "     review_comment = :c, reviewed_at = NOW()"
                " WHERE id = :id"
            ),
            {"id": request_id, "rev": admin["id"], "c": body.comment if body else None},
        )
        await session.execute(
            text(
                "UPDATE governance.department_tools"
                " SET status = 'approved', updated_at = NOW()"
                " WHERE id = :tid"
            ),
            {"tid": row["department_tool_id"]},
        )
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    return {"request_id": request_id, "status": "approved"}


@router.post("/{request_id}/reject")
async def reject_request(
    request_id: str,
    body: ReviewBody,
    admin: dict = Depends(require_global_admin),
    session: AsyncSession = Depends(get_session),
):
    if not body.comment:
        raise HTTPException(status_code=400, detail="Rejection requires a comment")

    r = await session.execute(
        text(
            "SELECT id, department_tool_id, status FROM governance.dept_tool_approval_requests"
            " WHERE id = :id"
        ),
        {"id": request_id},
    )
    row = r.mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Approval request not found")
    if row["status"] != "pending":
        raise HTTPException(status_code=409, detail=f"Request already {row['status']}")

    try:
        await session.execute(
            text(
                "UPDATE governance.dept_tool_approval_requests"
                " SET status = 'rejected', reviewer_id = :rev,"
                "     review_comment = :c, reviewed_at = NOW()"
                " WHERE id = :id"
            ),
            {"id": request_id, "rev": admin["id"], "c": body.comment},
        )
        await session.execute(
            text(
                "UPDATE governance.department_tools"
                " SET status = 'rejected', updated_at = NOW()"
                " WHERE id = :tid"
            ),
            {"tid": row["department_tool_id"]},
        )
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    return {"request_id": request_id, "status": "rejected"}
