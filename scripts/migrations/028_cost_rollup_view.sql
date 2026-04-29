-- =============================================================================
-- Migration 028: Department-level cost rollup view
-- Purpose: Aggregate harness.session_budgets spend by department x month so
--          observability can back Post 9's "every dollar is traceable" claim
--          with a real query instead of aspirational copy.
-- Scope:   Department-level only. No org-entity / no user-level aggregation
--          (explicit product decision -- per-user rollup would surface
--          per-employee spend which is out of scope for v1).
-- Owner:   Observability service (read-only consumer of harness data).
--
-- Join path:
--   harness.session_budgets.user_id
--     -> identity.users.id
--     -> identity.users.department_id
--     -> identity.departments.id
--
-- Note on period column: session_budgets does NOT have `created_at`; it has
-- `started_at`. We bucket on started_at, which is what a cost-attribution
-- question actually wants (when did the agent session begin spending?).
--
-- Note on unmapped users: identity.users.department_id is nullable
-- (added by migration 004 as additive). Sessions for users without a
-- department_id are grouped into a NULL department bucket rather than
-- dropped -- the observability endpoint can surface them as
-- "Unassigned" so a finance reviewer can tell at a glance how much
-- spend is unattributed.
-- =============================================================================

BEGIN;

CREATE OR REPLACE VIEW governance.v_cost_rollup_by_department_month AS
SELECT
    d.id                                              AS department_id,
    d.name                                            AS department_name,
    date_trunc('month', sb.started_at)::date          AS period_month,
    COUNT(DISTINCT sb.session_id)                     AS session_count,
    COALESCE(SUM(sb.token_spent), 0)::bigint          AS token_total,
    COALESCE(SUM(sb.cost_spent_cents), 0)::bigint     AS cost_spent_cents_total,
    SUM(
        CASE WHEN sb.status = 'budget_exceeded' THEN 1 ELSE 0 END
    )::bigint                                         AS budget_exceeded_count
FROM harness.session_budgets sb
JOIN identity.users        u ON sb.user_id = u.id
LEFT JOIN identity.departments d ON u.department_id = d.id
GROUP BY d.id, d.name, date_trunc('month', sb.started_at);

COMMENT ON VIEW governance.v_cost_rollup_by_department_month IS
    'Department x month rollup of harness.session_budgets. Feeds '
    'GET /api/v1/cost-rollup/departments in the observability service. '
    'Sessions for users with no department_id appear in a NULL-department '
    'row so unattributed spend is visible rather than silently dropped.';

COMMIT;
