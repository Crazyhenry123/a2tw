"""Cost rollup routes -- department-level spend aggregation.

Reads `governance.v_cost_rollup_by_department_month` (migration 028) and
returns one row per (department, month) for the requested period. Backs
the "every dollar is traceable" claim with a real query, not copy.

Scope: department-level only (explicit v1 product decision -- per-user
rollup is out of scope to avoid surfacing per-employee spend).

RBAC:
  - role_level == 0 (global admin): sees all departments
  - role_level == 1 (dept admin):   sees only their own department_id
  - role_level >  1:                HTTP 403

Caller registration: app/main.py imports this router as `cost_rollup`
and mounts it under prefix `/api/v1`.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import get_current_user, get_session
from app.schemas.cost_rollup import CostRollupResponse, CostRollupRow

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/cost-rollup", tags=["cost-rollup"])

_PERIOD_RE = re.compile(r"^(\d{4})-(\d{2})$")


def _resolve_period(period: str | None) -> tuple[str, str]:
    """Return (period_label 'YYYY-MM', period_start 'YYYY-MM-01') or raise 400."""
    if period is None:
        now = datetime.now(timezone.utc)
        label = f"{now.year:04d}-{now.month:02d}"
        return label, f"{label}-01"

    m = _PERIOD_RE.match(period)
    if not m:
        raise HTTPException(
            status_code=400,
            detail="period must be in YYYY-MM format",
        )
    year, month = int(m.group(1)), int(m.group(2))
    if not (1 <= month <= 12):
        raise HTTPException(status_code=400, detail="period month must be 1-12")
    # Range-check year to reject obvious typos (e.g. 0202-04) without being
    # overly strict about the future.
    if year < 2020 or year > 2100:
        raise HTTPException(status_code=400, detail="period year out of range")
    return period, f"{period}-01"


_ROLLUP_BASE_SQL = (
    "SELECT department_id, department_name, period_month, session_count,"
    " token_total, cost_spent_cents_total, budget_exceeded_count"
    " FROM governance.v_cost_rollup_by_department_month"
    " WHERE period_month = :period_start"
)


@router.get("/departments", response_model=CostRollupResponse)
async def list_department_rollup(
    session: Annotated[AsyncSession, Depends(get_session)],
    user: Annotated[dict, Depends(get_current_user)],
    period: str | None = Query(
        None,
        description="Month in YYYY-MM (UTC). Defaults to the current month.",
    ),
) -> CostRollupResponse:
    """Department-level cost rollup for one month."""
    role_level = user.get("role_level", 99)
    if role_level > 1:
        raise HTTPException(
            status_code=403,
            detail="cost rollup requires dept_admin or global_admin",
        )

    period_label, period_start = _resolve_period(period)

    sql = _ROLLUP_BASE_SQL
    params: dict[str, object] = {"period_start": period_start}

    if role_level == 1:
        # Dept admin: filter to own department. If they have no
        # department_id on their user row, deny rather than silently
        # leaking the NULL-department (unattributed) bucket.
        own_dept = user.get("department_id")
        if not own_dept:
            raise HTTPException(
                status_code=403,
                detail="dept_admin has no department_id assigned",
            )
        sql = sql + " AND department_id = :dept_id"
        params["dept_id"] = own_dept

    sql = sql + " ORDER BY department_name NULLS LAST"

    result = await session.execute(text(sql), params)
    rows = [
        CostRollupRow(
            department_id=str(r["department_id"]) if r["department_id"] else None,
            department_name=r["department_name"],
            period_month=r["period_month"].isoformat(),
            session_count=int(r["session_count"] or 0),
            token_total=int(r["token_total"] or 0),
            cost_spent_cents_total=int(r["cost_spent_cents_total"] or 0),
            budget_exceeded_count=int(r["budget_exceeded_count"] or 0),
        )
        for r in result.mappings().all()
    ]

    return CostRollupResponse(period=period_label, rows=rows)
