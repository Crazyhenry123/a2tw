-- 028_deployments_soft_delete.sql
-- Soft-delete support for deployments.deployments.
--
-- Shape:
--   deleted_at TIMESTAMPTZ NULL — source of truth for "is this row deleted".
--   status VARCHAR(20)          — already exists (migration 007); we add a
--                                 CHECK constraint codifying the allowlist,
--                                 including the new 'deleted' value the
--                                 DELETE endpoint will write.
--
-- The CHECK is added with NOT VALID so existing rows (which may contain
-- historical values we haven't audited) are grandfathered in; only new
-- INSERT/UPDATE are policed. A follow-up migration can VALIDATE the
-- constraint once existing data is audited.
--
-- Idempotency: every statement is safe to re-run.

BEGIN;

ALTER TABLE deployments.deployments
    ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ NULL;

-- Allow-list of legal status values. Writers today: build_orchestrator.py
-- emits 'building' | 'failed' | 'deployed' | 'stopped'; DELETE endpoint
-- will emit 'deleted'. Anything else is a bug.
--
-- DROP + ADD (instead of plain ADD IF NOT EXISTS) keeps the allowlist
-- authoritative: if the constraint already exists from an earlier run we
-- replace it so the list stays in sync with this file.
ALTER TABLE deployments.deployments
    DROP CONSTRAINT IF EXISTS deployments_status_allowlist;
ALTER TABLE deployments.deployments
    ADD CONSTRAINT deployments_status_allowlist
    CHECK (status IN ('building', 'failed', 'deployed', 'stopped', 'deleted'))
    NOT VALID;

-- Partial index — the vast majority of rows stay deleted_at IS NULL, so we
-- only index the small set we actively filter on.
CREATE INDEX IF NOT EXISTS idx_deployments_deleted_at
    ON deployments.deployments (deleted_at)
    WHERE deleted_at IS NOT NULL;

COMMIT;
