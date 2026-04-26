-- Migration 019: Deployment events timeline + checkpoint/retry support.
--
-- PR 3 of the agentcore-deploy split. Lands the event_emitter + SSE +
-- per-step-retry plumbing that depend on this schema:
--
--   1. deployments.deployment_events — append-only per-substep timeline.
--      sequence_num is BIGSERIAL so consumers can tail with a cursor.
--   2. deployments.deployments gets two new columns:
--        - checkpoint_step: the last successfully-completed step, written
--          after each step succeeds. Used by run_from_step() so a retry
--          picks up where the last run failed.
--        - retry_count: incremented on every run_from_step() call so the
--          UI can surface "retry #3 of step 'deploy'".
--
-- Safe to re-run (IF NOT EXISTS throughout). Migration 017 renumbered
-- the branch's original 010 to avoid collision with main's earlier 010.

BEGIN;

CREATE TABLE IF NOT EXISTS deployments.deployment_events (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    deployment_id  UUID NOT NULL REFERENCES deployments.deployments(id) ON DELETE CASCADE,
    step           VARCHAR(64) NOT NULL,
    substep        VARCHAR(128),
    level          VARCHAR(16) NOT NULL DEFAULT 'info',  -- info | warn | error | success
    message        TEXT NOT NULL,
    detail         JSONB,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sequence_num   BIGSERIAL
);

CREATE INDEX IF NOT EXISTS idx_events_deployment
    ON deployments.deployment_events(deployment_id, sequence_num);

ALTER TABLE deployments.deployments
    ADD COLUMN IF NOT EXISTS checkpoint_step VARCHAR(64),
    ADD COLUMN IF NOT EXISTS retry_count     INTEGER NOT NULL DEFAULT 0;

COMMIT;
