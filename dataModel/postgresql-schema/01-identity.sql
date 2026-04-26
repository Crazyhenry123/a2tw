-- =============================================================================
-- Agent2TheWorld Platform — Identity & Access Schema
-- Schema: identity
-- Owner Service: Identity & Access Service
-- Tables: users, roles, quota_templates, quota_usage
-- =============================================================================

BEGIN;

-- ---------------------------------------------------------------------------
-- Schema
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS identity;

-- ---------------------------------------------------------------------------
-- Trigger helper (defined once; re-used by every schema via schema-qualified call)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION identity.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------------
-- ENUMs
-- ---------------------------------------------------------------------------
CREATE TYPE identity.user_status AS ENUM (
    'active',
    'suspended',
    'deactivated'
);

CREATE TYPE identity.quota_resource_type AS ENUM (
    'workspaces',
    'mobs_per_workspace',
    'agents',
    'deployed_systems',
    'monthly_tokens',
    'storage_bytes'
);

-- ---------------------------------------------------------------------------
-- Table: roles
-- ---------------------------------------------------------------------------
CREATE TABLE identity.roles (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(120) NOT NULL,
    level           INTEGER     NOT NULL,
    permissions     JSONB       NOT NULL DEFAULT '[]'::jsonb,
    quota_template_id UUID,                                        -- FK: identity.quota_templates (deferred below)
    is_system       BOOLEAN     NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_roles_name        UNIQUE (name),
    CONSTRAINT chk_roles_level      CHECK (level >= 0 AND level <= 10),
    CONSTRAINT chk_roles_name_len   CHECK (char_length(name) >= 1 AND char_length(name) <= 120)
);

COMMENT ON TABLE  identity.roles                IS 'RBAC role definitions with hierarchical levels.';
COMMENT ON COLUMN identity.roles.level          IS 'Hierarchy: 0=superadmin, 1=dept_admin, 2=user, 3=readonly.';
COMMENT ON COLUMN identity.roles.permissions    IS 'JSONB array of permission strings, e.g. ["agents:create","mobs:read"].';
COMMENT ON COLUMN identity.roles.is_system      IS 'TRUE for built-in roles that cannot be deleted.';

CREATE TRIGGER trg_roles_updated_at
    BEFORE UPDATE ON identity.roles
    FOR EACH ROW EXECUTE FUNCTION identity.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: quota_templates
-- ---------------------------------------------------------------------------
CREATE TABLE identity.quota_templates (
    id                      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name                    VARCHAR(120) NOT NULL,
    max_workspaces          INTEGER     NOT NULL DEFAULT 5,
    max_mobs_per_workspace  INTEGER     NOT NULL DEFAULT 10,
    max_agents              INTEGER     NOT NULL DEFAULT 50,
    max_deployed_systems    INTEGER     NOT NULL DEFAULT 5,
    monthly_token_limit     BIGINT      NOT NULL DEFAULT 10000000,
    storage_limit_bytes     BIGINT      NOT NULL DEFAULT 10737418240, -- 10 GB
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_quota_templates_name             UNIQUE (name),
    CONSTRAINT chk_quota_templates_name_len        CHECK (char_length(name) >= 1 AND char_length(name) <= 120),
    CONSTRAINT chk_quota_templates_max_workspaces  CHECK (max_workspaces >= 0),
    CONSTRAINT chk_quota_templates_max_agents      CHECK (max_agents >= 0),
    CONSTRAINT chk_quota_templates_token_limit     CHECK (monthly_token_limit >= 0),
    CONSTRAINT chk_quota_templates_storage         CHECK (storage_limit_bytes >= 0)
);

COMMENT ON TABLE  identity.quota_templates IS 'Predefined resource quota bundles assigned to roles.';

CREATE TRIGGER trg_quota_templates_updated_at
    BEFORE UPDATE ON identity.quota_templates
    FOR EACH ROW EXECUTE FUNCTION identity.set_updated_at();

-- Now add the FK from roles → quota_templates
ALTER TABLE identity.roles
    ADD CONSTRAINT fk_roles_quota_template_id
    FOREIGN KEY (quota_template_id) REFERENCES identity.quota_templates (id)
    ON DELETE SET NULL;

CREATE INDEX idx_roles_quota_template_id ON identity.roles (quota_template_id);

-- ---------------------------------------------------------------------------
-- Table: users
-- ---------------------------------------------------------------------------
CREATE TABLE identity.users (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    cognito_sub     VARCHAR(255) NOT NULL,
    email           VARCHAR(320) NOT NULL,
    display_name    VARCHAR(200) NOT NULL,
    avatar_url      TEXT,
    department      VARCHAR(200) NOT NULL DEFAULT '',
    job_title       VARCHAR(200) NOT NULL DEFAULT '',
    role_id         UUID        NOT NULL,
    status          identity.user_status NOT NULL DEFAULT 'active',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_users_cognito_sub  UNIQUE (cognito_sub),
    CONSTRAINT uq_users_email        UNIQUE (email),
    CONSTRAINT chk_users_email_len   CHECK (char_length(email) >= 5 AND char_length(email) <= 320),
    CONSTRAINT chk_users_display_name_len CHECK (char_length(display_name) >= 1 AND char_length(display_name) <= 200),
    CONSTRAINT fk_users_role_id      FOREIGN KEY (role_id) REFERENCES identity.roles (id) ON DELETE RESTRICT
);

COMMENT ON TABLE  identity.users              IS 'Platform user profiles sourced from SSO (Cognito + IAM Identity Center).';
COMMENT ON COLUMN identity.users.cognito_sub  IS 'Subject identifier from Amazon Cognito.';
COMMENT ON COLUMN identity.users.department   IS 'Extracted from SSO SAML/OIDC claims.';
COMMENT ON COLUMN identity.users.job_title    IS 'Extracted from SSO SAML/OIDC claims.';

CREATE INDEX idx_users_role_id    ON identity.users (role_id);
CREATE INDEX idx_users_email      ON identity.users (email);
CREATE INDEX idx_users_department  ON identity.users (department);
CREATE INDEX idx_users_status      ON identity.users (status);
CREATE INDEX idx_users_created_at  ON identity.users (created_at);

CREATE TRIGGER trg_users_updated_at
    BEFORE UPDATE ON identity.users
    FOR EACH ROW EXECUTE FUNCTION identity.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: quota_usage
-- ---------------------------------------------------------------------------
CREATE TABLE identity.quota_usage (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID        NOT NULL,
    resource_type   identity.quota_resource_type NOT NULL,
    current_usage   BIGINT      NOT NULL DEFAULT 0,
    period_start    DATE        NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_quota_usage_user_id  FOREIGN KEY (user_id) REFERENCES identity.users (id) ON DELETE CASCADE,
    CONSTRAINT uq_quota_usage_user_type_period UNIQUE (user_id, resource_type, period_start),
    CONSTRAINT chk_quota_usage_current CHECK (current_usage >= 0)
);

COMMENT ON TABLE  identity.quota_usage IS 'Tracks per-user resource consumption per billing period.';
COMMENT ON COLUMN identity.quota_usage.period_start IS 'First day of the billing period this row covers.';

CREATE INDEX idx_quota_usage_user_id       ON identity.quota_usage (user_id);
CREATE INDEX idx_quota_usage_period_start  ON identity.quota_usage (period_start);
CREATE INDEX idx_quota_usage_user_type     ON identity.quota_usage (user_id, resource_type);

CREATE TRIGGER trg_quota_usage_updated_at
    BEFORE UPDATE ON identity.quota_usage
    FOR EACH ROW EXECUTE FUNCTION identity.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: user_quota_overrides
-- Per-user quota limit overrides set by department admins.
-- When present, these override the role-level quota_template defaults.
-- ---------------------------------------------------------------------------
CREATE TABLE identity.user_quota_overrides (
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

COMMENT ON TABLE identity.user_quota_overrides IS 'Per-user quota limit overrides. NULL columns fall back to the role quota_template.';

CREATE TRIGGER trg_user_quota_overrides_updated_at
    BEFORE UPDATE ON identity.user_quota_overrides
    FOR EACH ROW EXECUTE FUNCTION identity.set_updated_at();

COMMIT;
