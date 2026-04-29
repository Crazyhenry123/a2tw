"""Cost rollup API schemas.

Response shape for GET /api/v1/cost-rollup/departments. Mirrors the columns
of governance.v_cost_rollup_by_department_month (migration 028).
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class CostRollupRow(BaseModel):
    """One (department, month) rollup row.

    department_id / department_name are nullable so unattributed spend
    (users with no department_id) surfaces as a row rather than being
    silently dropped by the view's LEFT JOIN.
    """

    department_id: str | None = Field(
        default=None,
        description="identity.departments.id, or None for unattributed users",
    )
    department_name: str | None = Field(
        default=None,
        description="identity.departments.name, or None for unattributed users",
    )
    period_month: str = Field(
        description="First day of the month as YYYY-MM-DD (UTC)",
    )
    session_count: int = Field(
        ge=0,
        description="Distinct session_ids that started this month",
    )
    token_total: int = Field(
        ge=0,
        description="Sum of token_spent across sessions in the bucket",
    )
    cost_spent_cents_total: int = Field(
        ge=0,
        description="Sum of cost_spent_cents (nullable-safe; 0 when all NULL)",
    )
    budget_exceeded_count: int = Field(
        ge=0,
        description="Sessions whose status == 'budget_exceeded'",
    )


class CostRollupResponse(BaseModel):
    """Envelope for the departments rollup endpoint.

    Matches the project convention of returning a typed envelope (see the
    proposal-scan endpoint shape) rather than a bare array, so future
    additions (pagination cursor, totals row, warnings) don't break clients.
    """

    period: str = Field(description="Requested period, as YYYY-MM")
    rows: list[CostRollupRow]
