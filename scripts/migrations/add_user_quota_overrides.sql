-- Migration: Add identity.user_quota_overrides table
-- Per-user quota limit overrides set by department admins.

BEGIN;

CREATE TABLE IF NOT EXISTS identity.user_quota_overrides (
    user_id                 UUID        PRIMARY KEY,
    max_workspaces          INTEGER,
    max_agents              INTEGER,
    max_mobs                INTEGER,
    max_deployed_systems    INTEGER,
    monthly_token_limit     BIGINT,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_user_quota_overrides_user_id FOREIGN KEY (user_id) REFERENCES identity.users (id) ON DELETE CASCADE
);

CREATE TRIGGER trg_user_quota_overrides_updated_at
    BEFORE UPDATE ON identity.user_quota_overrides
    FOR EACH ROW EXECUTE FUNCTION identity.set_updated_at();

COMMIT;
