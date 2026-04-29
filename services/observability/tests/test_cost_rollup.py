"""Lightweight tests for the cost-rollup schema + router shape.

No DB / HTTP test infra existed for the observability service at the time
this was added, so per the task spec these are pure Pydantic + router-object
tests -- construct models with synthetic data, assert the route is wired.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make `app.*` importable when pytest is invoked from the repo root.
_SVC_ROOT = Path(__file__).resolve().parents[1]
if str(_SVC_ROOT) not in sys.path:
    sys.path.insert(0, str(_SVC_ROOT))


def test_cost_rollup_row_accepts_full_row():
    from app.schemas.cost_rollup import CostRollupRow

    row = CostRollupRow(
        department_id="11111111-1111-1111-1111-111111111111",
        department_name="Finance",
        period_month="2026-04-01",
        session_count=42,
        token_total=1_250_000,
        cost_spent_cents_total=4_500,
        budget_exceeded_count=1,
    )
    assert row.department_name == "Finance"
    assert row.period_month == "2026-04-01"
    assert row.cost_spent_cents_total == 4_500
    assert row.budget_exceeded_count == 1


def test_cost_rollup_row_allows_null_department():
    """Unattributed spend (users with no department_id) must round-trip."""
    from app.schemas.cost_rollup import CostRollupRow

    row = CostRollupRow(
        department_id=None,
        department_name=None,
        period_month="2026-04-01",
        session_count=3,
        token_total=17_000,
        cost_spent_cents_total=0,
        budget_exceeded_count=0,
    )
    assert row.department_id is None
    assert row.department_name is None
    assert row.cost_spent_cents_total == 0


def test_cost_rollup_response_envelope():
    from app.schemas.cost_rollup import CostRollupResponse, CostRollupRow

    resp = CostRollupResponse(
        period="2026-04",
        rows=[
            CostRollupRow(
                department_id="22222222-2222-2222-2222-222222222222",
                department_name="Engineering",
                period_month="2026-04-01",
                session_count=128,
                token_total=9_800_000,
                cost_spent_cents_total=31_200,
                budget_exceeded_count=2,
            )
        ],
    )
    assert resp.period == "2026-04"
    assert len(resp.rows) == 1
    assert resp.rows[0].department_name == "Engineering"


def test_cost_rollup_router_registers_departments_route():
    """Smoke-check: router exists and the /departments path is registered."""
    from app.routers import cost_rollup

    paths = {getattr(r, "path", None) for r in cost_rollup.router.routes}
    assert "/cost-rollup/departments" in paths
