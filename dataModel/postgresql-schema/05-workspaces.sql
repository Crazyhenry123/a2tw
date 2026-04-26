-- =============================================================================
-- Agent2TheWorld Platform — Workspaces Schema
-- Schema: workspaces
-- Owner Service: Workspace Service
-- Tables: workspaces, workspace_mobs, workspace_memory_configs,
--         workspace_validation_configs, workspace_observability_configs
-- =============================================================================

BEGIN;

-- ---------------------------------------------------------------------------
-- Schema
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS workspaces;

-- ---------------------------------------------------------------------------
-- Trigger helper
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION workspaces.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------------
-- ENUMs
-- ---------------------------------------------------------------------------
CREATE TYPE workspaces.workspace_status AS ENUM (
    'active',
    'archived'
);

CREATE TYPE workspaces.concurrency_control AS ENUM (
    'optimistic_locking',
    'version_number'
);

CREATE TYPE workspaces.validation_mode AS ENUM (
    'synchronous',
    'asynchronous'
);

CREATE TYPE workspaces.log_level AS ENUM (
    'debug',
    'info',
    'warn',
    'error'
);

-- ---------------------------------------------------------------------------
-- Table: workspaces
-- ---------------------------------------------------------------------------
CREATE TABLE workspaces.workspaces (
    id                  UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID        NOT NULL,                     -- FK: identity.users (app-layer)
    name                VARCHAR(200) NOT NULL,
    description         TEXT        NOT NULL DEFAULT '',
    business_scenario   TEXT        NOT NULL DEFAULT '',
    status              workspaces.workspace_status NOT NULL DEFAULT 'active',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_workspaces_name_len CHECK (char_length(name) >= 1 AND char_length(name) <= 200)
);

COMMENT ON TABLE  workspaces.workspaces                  IS 'Top-level organizational containers grouping MOBs and global resources.';
COMMENT ON COLUMN workspaces.workspaces.user_id          IS 'Owner. FK: identity.users (app-layer).';
COMMENT ON COLUMN workspaces.workspaces.business_scenario IS 'High-level description of the business problem this workspace addresses.';

CREATE INDEX idx_workspaces_user_id    ON workspaces.workspaces (user_id);
CREATE INDEX idx_workspaces_status     ON workspaces.workspaces (status);
CREATE INDEX idx_workspaces_created_at ON workspaces.workspaces (created_at);
CREATE INDEX idx_workspaces_user_status ON workspaces.workspaces (user_id, status);

CREATE TRIGGER trg_workspaces_updated_at
    BEFORE UPDATE ON workspaces.workspaces
    FOR EACH ROW EXECUTE FUNCTION workspaces.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: workspace_mobs (many-to-many: workspace <-> mob)
-- ---------------------------------------------------------------------------
CREATE TABLE workspaces.workspace_mobs (
    workspace_id    UUID        NOT NULL,
    mob_id          UUID        NOT NULL,                         -- FK: mobs.mobs (app-layer)
    added_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_workspace_mobs PRIMARY KEY (workspace_id, mob_id),
    CONSTRAINT fk_workspace_mobs_workspace_id
        FOREIGN KEY (workspace_id) REFERENCES workspaces.workspaces (id) ON DELETE CASCADE
);

COMMENT ON TABLE  workspaces.workspace_mobs         IS 'Junction table: MOBs assigned to a workspace.';
COMMENT ON COLUMN workspaces.workspace_mobs.mob_id  IS 'FK: mobs.mobs (app-layer).';

CREATE INDEX idx_workspace_mobs_mob_id       ON workspaces.workspace_mobs (mob_id);
CREATE INDEX idx_workspace_mobs_workspace_id ON workspaces.workspace_mobs (workspace_id);

-- ---------------------------------------------------------------------------
-- Table: workspace_memory_configs (1:1 with workspaces)
-- ---------------------------------------------------------------------------
CREATE TABLE workspaces.workspace_memory_configs (
    workspace_id        UUID        PRIMARY KEY,
    enabled             BOOLEAN     NOT NULL DEFAULT TRUE,
    max_capacity_tokens BIGINT      NOT NULL DEFAULT 500000,
    concurrency_control workspaces.concurrency_control NOT NULL DEFAULT 'optimistic_locking',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_workspace_memory_configs_workspace_id
        FOREIGN KEY (workspace_id) REFERENCES workspaces.workspaces (id) ON DELETE CASCADE,
    CONSTRAINT chk_workspace_memory_configs_capacity CHECK (max_capacity_tokens >= 0)
);

COMMENT ON TABLE workspaces.workspace_memory_configs IS 'Global cross-MOB memory configuration for a workspace.';

CREATE TRIGGER trg_workspace_memory_configs_updated_at
    BEFORE UPDATE ON workspaces.workspace_memory_configs
    FOR EACH ROW EXECUTE FUNCTION workspaces.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: workspace_validation_configs (1:1 with workspaces)
-- ---------------------------------------------------------------------------
CREATE TABLE workspaces.workspace_validation_configs (
    workspace_id                UUID        PRIMARY KEY,
    eval_model_id               VARCHAR(200),
    eval_criteria               JSONB       NOT NULL DEFAULT '{}'::jsonb,
    benchmark_dataset_s3_key    VARCHAR(1024),
    validation_rules            JSONB       NOT NULL DEFAULT '[]'::jsonb,
    validation_mode             workspaces.validation_mode NOT NULL DEFAULT 'synchronous',
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_workspace_validation_configs_workspace_id
        FOREIGN KEY (workspace_id) REFERENCES workspaces.workspaces (id) ON DELETE CASCADE
);

COMMENT ON TABLE  workspaces.workspace_validation_configs                  IS 'Model evaluation / validation settings for a workspace.';
COMMENT ON COLUMN workspaces.workspace_validation_configs.eval_model_id    IS 'Bedrock model used for evaluation.';
COMMENT ON COLUMN workspaces.workspace_validation_configs.eval_criteria    IS '{ accuracy, relevance, safety, format } — weighted scoring criteria.';
COMMENT ON COLUMN workspaces.workspace_validation_configs.validation_rules IS 'Array of { type: "regex|json_schema|script", definition }.';

CREATE INDEX idx_workspace_validation_configs_eval_criteria ON workspaces.workspace_validation_configs USING GIN (eval_criteria);

CREATE TRIGGER trg_workspace_validation_configs_updated_at
    BEFORE UPDATE ON workspaces.workspace_validation_configs
    FOR EACH ROW EXECUTE FUNCTION workspaces.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: workspace_observability_configs (1:1 with workspaces)
-- ---------------------------------------------------------------------------
CREATE TABLE workspaces.workspace_observability_configs (
    workspace_id            UUID        PRIMARY KEY,
    metrics_enabled         BOOLEAN     NOT NULL DEFAULT TRUE,
    log_level               workspaces.log_level NOT NULL DEFAULT 'info',
    alert_rules             JSONB       NOT NULL DEFAULT '[]'::jsonb,
    tracing_enabled         BOOLEAN     NOT NULL DEFAULT TRUE,
    cloudwatch_namespace    VARCHAR(256),
    webhook_url             VARCHAR(2048),
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_workspace_observability_configs_workspace_id
        FOREIGN KEY (workspace_id) REFERENCES workspaces.workspaces (id) ON DELETE CASCADE,
    CONSTRAINT chk_workspace_observability_configs_webhook_url
        CHECK (webhook_url IS NULL OR char_length(webhook_url) <= 2048)
);

COMMENT ON TABLE  workspaces.workspace_observability_configs             IS 'Metric collection, logging, tracing, and alerting settings.';
COMMENT ON COLUMN workspaces.workspace_observability_configs.alert_rules IS 'Array of { metric, operator, threshold, channels }.';

CREATE INDEX idx_workspace_observability_configs_alert_rules ON workspaces.workspace_observability_configs USING GIN (alert_rules);

CREATE TRIGGER trg_workspace_observability_configs_updated_at
    BEFORE UPDATE ON workspaces.workspace_observability_configs
    FOR EACH ROW EXECUTE FUNCTION workspaces.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: workspace_credentials (many-to-many: workspace <-> credential/resource)
-- ---------------------------------------------------------------------------
CREATE TABLE workspaces.workspace_credentials (
    workspace_id    UUID            NOT NULL,
    resource_name   VARCHAR(256)    NOT NULL,       -- matches credential resource name
    resource_type   VARCHAR(100)    NOT NULL,       -- e.g. s3_bucket, rds_instance, dynamodb_table
    added_at        TIMESTAMPTZ     NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_workspace_credentials PRIMARY KEY (workspace_id, resource_name),
    CONSTRAINT fk_workspace_credentials_workspace_id
        FOREIGN KEY (workspace_id) REFERENCES workspaces.workspaces (id) ON DELETE CASCADE
);

COMMENT ON TABLE  workspaces.workspace_credentials              IS 'Junction table: AWS resources/credentials assigned to a workspace.';
COMMENT ON COLUMN workspaces.workspace_credentials.resource_name IS 'Resource identifier matching credential service resource name.';

CREATE INDEX idx_workspace_credentials_workspace_id ON workspaces.workspace_credentials (workspace_id);

COMMIT;
