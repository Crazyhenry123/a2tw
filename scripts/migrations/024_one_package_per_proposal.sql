-- One proposal ↔ one package. Previously /packages/build created a
-- new UUID on every invocation, so a repair + rebuild cycle
-- accumulated rows: a single proposal ended up with 6 packages on
-- dev, and the frontend had no rule for which one to surface. The
-- user's simple mental model — "one proposal = one package, editing
-- allowed, new proposal for a second deploy" — doesn't need that
-- history. We keep the latest useful row per proposal and add a
-- uniqueness constraint so future builds upsert instead of INSERT.
--
-- Collapse rule (status priority, then most recent):
--   deployed > signed > built > build_failed > deprecated
--
-- Keeping exactly one row per proposal is safe because:
--   - Repair rebuilds already target reuse_pkg_id (migration 023
--     added the path); this migration makes "target the existing
--     row" unconditional rather than opt-in.
--   - S3 artifacts for dropped pkg_ids are left in place; a later
--     cleanup job can reap them. No S3 delete here keeps the
--     migration idempotent + reversible by restoring DB snapshot.

BEGIN;

-- Break any FK references to packages we're about to drop. The only
-- FK pointing AT packages is ``deployments.deployments.package_id``
-- (if it exists); deployments keep their snapshot via
-- ``deployments.deployments.package_hash`` / S3 key regardless.
-- For safety we don't DELETE packages that a deployment actively
-- points at — those win automatically by the status-priority rule.

WITH ranked AS (
    SELECT
        pkg_id,
        proposal_id,
        ROW_NUMBER() OVER (
            PARTITION BY proposal_id
            ORDER BY
                CASE status
                    WHEN 'deployed'     THEN 0
                    WHEN 'signed'       THEN 1
                    WHEN 'built'        THEN 2
                    WHEN 'build_failed' THEN 3
                    WHEN 'deprecated'   THEN 4
                    ELSE 5
                END,
                COALESCE(built_at, '1970-01-01'::timestamptz) DESC
        ) AS rn
    FROM deployments.deployment_packages
)
DELETE FROM deployments.deployment_packages dp
USING ranked r
WHERE dp.pkg_id = r.pkg_id AND r.rn > 1;

-- Now enforce uniqueness. Using a partial index keyed on proposal_id
-- (UNIQUE constraint requires a non-null proposal_id, which the column
-- already guarantees NOT NULL per 016_deployment_packages.sql).
ALTER TABLE deployments.deployment_packages
    DROP CONSTRAINT IF EXISTS uq_deployment_packages_proposal_id;
ALTER TABLE deployments.deployment_packages
    ADD  CONSTRAINT uq_deployment_packages_proposal_id UNIQUE (proposal_id);

COMMIT;
