-- =============================================================================
-- Migration 008: Data Sources Schema
-- Purpose: User-defined data source bindings to specific leaf AWS resources
--          (S3 prefixes, DynamoDB tables, Bedrock KBs, etc.) that can be
--          assigned to MOBs and Workspaces for building AI systems.
-- =============================================================================

BEGIN;

CREATE SCHEMA IF NOT EXISTS data_sources;

-- ---------------------------------------------------------------------------
-- Primary table
-- ---------------------------------------------------------------------------
CREATE TABLE data_sources.data_sources (
    id                      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID        NOT NULL,
    name                    VARCHAR(200) NOT NULL,
    description             TEXT        NOT NULL DEFAULT '',
    source_type             VARCHAR(30) NOT NULL,
    source_config           JSONB       NOT NULL DEFAULT '{}'::jsonb,
    discovered_resource_arn VARCHAR(2048),
    region                  VARCHAR(64) NOT NULL DEFAULT 'us-east-1',
    status                  VARCHAR(20) NOT NULL DEFAULT 'active',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_ds_name_len CHECK (char_length(name) >= 1 AND char_length(name) <= 200),
    CONSTRAINT chk_ds_source_type CHECK (source_type IN (
        's3_prefix', 'dynamodb_table', 'bedrock_kb', 'rds_database', 'opensearch_index'
    )),
    CONSTRAINT chk_ds_status CHECK (status IN ('active', 'archived', 'error'))
);

COMMENT ON TABLE data_sources.data_sources IS 'User-defined data source definitions pointing to specific leaf AWS resources.';

CREATE INDEX idx_ds_user_id ON data_sources.data_sources(user_id);
CREATE INDEX idx_ds_source_type ON data_sources.data_sources(source_type);
CREATE INDEX idx_ds_status ON data_sources.data_sources(status);
CREATE INDEX idx_ds_config ON data_sources.data_sources USING GIN (source_config);

-- ---------------------------------------------------------------------------
-- Junction: MOB <-> Data Source
-- ---------------------------------------------------------------------------
CREATE TABLE data_sources.mob_data_sources (
    mob_id          UUID NOT NULL,
    data_source_id  UUID NOT NULL REFERENCES data_sources.data_sources(id) ON DELETE CASCADE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (mob_id, data_source_id)
);

CREATE INDEX idx_mob_ds_data_source ON data_sources.mob_data_sources(data_source_id);

-- ---------------------------------------------------------------------------
-- Junction: Workspace <-> Data Source
-- ---------------------------------------------------------------------------
CREATE TABLE data_sources.workspace_data_sources (
    workspace_id    UUID NOT NULL,
    data_source_id  UUID NOT NULL REFERENCES data_sources.data_sources(id) ON DELETE CASCADE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (workspace_id, data_source_id)
);

CREATE INDEX idx_ws_ds_data_source ON data_sources.workspace_data_sources(data_source_id);

COMMIT;
