-- Phase 5.2 — repair_jobs table.
--
-- Tracks each run of the package-repair expert-agent loop. The
-- deployment router's POST /api/v1/packages/{pkg_id}/repair inserts
-- one row per job (status=queued), a Redis worker in system_generator
-- picks it up and runs package_repair.run(), writing progress and
-- outcome back to this row. GET /api/v1/packages/{pkg_id}/repair/{job_id}
-- reads it for the frontend progress UI.

CREATE SCHEMA IF NOT EXISTS deployments;

CREATE TABLE IF NOT EXISTS deployments.repair_jobs (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    package_id       UUID NOT NULL,
    proposal_id      UUID NOT NULL,
    workspace_id     UUID NOT NULL,
    user_id          UUID NOT NULL,
    status           TEXT NOT NULL
                     CHECK (status IN ('queued', 'running', 'succeeded',
                                       'failed', 'cancelled')),
    progress         JSONB,
    outcome          JSONB,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at       TIMESTAMPTZ,
    finished_at      TIMESTAMPTZ
);

-- Frontend polls by (package_id, id); worker picks oldest queued first.
CREATE INDEX IF NOT EXISTS idx_repair_jobs_package_id
    ON deployments.repair_jobs (package_id);

CREATE INDEX IF NOT EXISTS idx_repair_jobs_status_created
    ON deployments.repair_jobs (status, created_at)
    WHERE status IN ('queued', 'running');
