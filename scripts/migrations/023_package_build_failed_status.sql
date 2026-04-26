-- Phase 5 repair flow needs a row for every /packages/build call,
-- even when skill-authorization or code-validation finds issues. The
-- repair persona reads the row's manifest, applies patches, and
-- eventually re-promotes the package to 'built'. Before this change
-- the build endpoint raised 422 on findings and no row was created,
-- so the user landed on a dead-end error page with no path forward.
--
-- We widen the CHECK constraint so 'build_failed' is persistable; the
-- sign + deploy endpoints gate against this status separately so a
-- failed-build package can never promote without clearing findings.
--
-- Idempotent: drops the old constraint if it exists, re-adds with the
-- widened allowlist. Name matches the original migration
-- (016_deployment_packages.sql) so re-running doesn't duplicate.

-- The constraint was authored in 016_deployment_packages.sql under one
-- name, but dev RDS picked up the ``chk_`` name from a later migration
-- (likely a rename). Drop both defensively so this migration works on
-- any environment regardless of which name is live.
ALTER TABLE deployments.deployment_packages
    DROP CONSTRAINT IF EXISTS deployment_packages_status_check;
ALTER TABLE deployments.deployment_packages
    DROP CONSTRAINT IF EXISTS chk_deployment_packages_status;

ALTER TABLE deployments.deployment_packages
    ADD CONSTRAINT chk_deployment_packages_status
    CHECK (status IN (
        'built',
        'build_failed',
        'signed',
        'deployed',
        'deprecated'
    ));
