-- Migration 021: Workspace runtime roles.
--
-- Lets workspace owners register IAM role ARNs their deployed AI systems
-- will assume at runtime — either BYO (already exists in their AWS account)
-- or "scoped-template" (created by the platform via CreateRole against the
-- customer's AWS account).
--
-- These are distinct from credentials.credential_profiles (which store
-- AWS access keys) — runtime roles are assumed by Bedrock AgentCore when
-- it runs the deployed system, not by our control plane.
--
-- Safe to re-run (IF NOT EXISTS throughout).

BEGIN;

CREATE TABLE IF NOT EXISTS credentials.runtime_roles (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID        NOT NULL,
    workspace_id    UUID        NOT NULL,
    arn             VARCHAR(512) NOT NULL,
    name            VARCHAR(128) NOT NULL,
    -- byo: user entered an ARN they own
    -- scoped_template: platform-created via CreateRole with workspace-scoped policies
    -- default: sentinel row pointing at the platform default role (optional)
    source          VARCHAR(32)  NOT NULL DEFAULT 'byo',
    description     TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_runtime_roles_workspace_arn UNIQUE (workspace_id, arn),
    CONSTRAINT chk_runtime_roles_source CHECK (source IN ('byo', 'scoped_template', 'default'))
);

CREATE INDEX IF NOT EXISTS idx_runtime_roles_user_id
    ON credentials.runtime_roles (user_id);
CREATE INDEX IF NOT EXISTS idx_runtime_roles_workspace_id
    ON credentials.runtime_roles (workspace_id);

COMMENT ON TABLE credentials.runtime_roles
    IS 'IAM role ARNs that deployed AI systems assume at runtime, per workspace.';
COMMENT ON COLUMN credentials.runtime_roles.source
    IS 'Provenance: byo (user-owned), scoped_template (platform-created), default (platform sentinel).';

COMMIT;
