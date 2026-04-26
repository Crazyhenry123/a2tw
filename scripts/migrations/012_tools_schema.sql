-- Migration 012: Create tools schema (tools.tools, tool_versions, tool_approvals)
-- Mirrors dataModel/postgresql-schema/10-tools.sql so existing DBs gain the schema
-- before migration 013 creates the junction tables that reference it.
--
-- Idempotent: safe to run on fresh or already-partially-migrated DBs.

BEGIN;

CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE SCHEMA IF NOT EXISTS tools;

CREATE OR REPLACE FUNCTION tools.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ENUMs -----------------------------------------------------------------------
DO $$ BEGIN
    CREATE TYPE tools.tool_type AS ENUM (
        'api_call', 'code_execution', 'data_query', 'file_operation', 'composite'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE tools.tool_source AS ENUM ('system', 'organization', 'user');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE tools.tool_security_level AS ENUM ('public', 'internal', 'confidential');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE tools.tool_status AS ENUM (
        'draft', 'pending_approval', 'approved', 'published', 'delisted'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE tools.approval_status AS ENUM (
        'pending', 'approved', 'rejected', 'changes_requested'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- Table: tools.tools ----------------------------------------------------------
CREATE TABLE IF NOT EXISTS tools.tools (
    id                      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name                    VARCHAR(255) NOT NULL,
    description             TEXT        NOT NULL DEFAULT '',
    category                VARCHAR(128) NOT NULL DEFAULT '',
    tool_type               tools.tool_type NOT NULL,
    source                  tools.tool_source NOT NULL DEFAULT 'user',
    owner_id                UUID        NOT NULL,
    scope                   JSONB       NOT NULL DEFAULT '{}'::jsonb,
    security_level          tools.tool_security_level NOT NULL DEFAULT 'internal',
    status                  tools.tool_status NOT NULL DEFAULT 'draft',
    compatible_role_types   TEXT[]      NOT NULL DEFAULT '{}',
    endpoint_config         JSONB       NOT NULL DEFAULT '{}'::jsonb,
    current_version_id      UUID,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_tools_name_len      CHECK (char_length(name) >= 1 AND char_length(name) <= 255),
    CONSTRAINT chk_tools_category_len  CHECK (char_length(category) <= 128)
);

CREATE INDEX IF NOT EXISTS idx_tools_owner_id          ON tools.tools (owner_id);
CREATE INDEX IF NOT EXISTS idx_tools_status            ON tools.tools (status);
CREATE INDEX IF NOT EXISTS idx_tools_source            ON tools.tools (source);
CREATE INDEX IF NOT EXISTS idx_tools_tool_type         ON tools.tools (tool_type);
CREATE INDEX IF NOT EXISTS idx_tools_category          ON tools.tools (category);
CREATE INDEX IF NOT EXISTS idx_tools_current_version   ON tools.tools (current_version_id);
CREATE INDEX IF NOT EXISTS idx_tools_created_at        ON tools.tools (created_at);
CREATE INDEX IF NOT EXISTS idx_tools_scope             ON tools.tools USING GIN (scope);
CREATE INDEX IF NOT EXISTS idx_tools_endpoint_config   ON tools.tools USING GIN (endpoint_config);
CREATE INDEX IF NOT EXISTS idx_tools_name_trgm         ON tools.tools USING GIN (name gin_trgm_ops);
CREATE INDEX IF NOT EXISTS idx_tools_description_trgm  ON tools.tools USING GIN (description gin_trgm_ops);

DROP TRIGGER IF EXISTS trg_tools_updated_at ON tools.tools;
CREATE TRIGGER trg_tools_updated_at
    BEFORE UPDATE ON tools.tools
    FOR EACH ROW EXECUTE FUNCTION tools.set_updated_at();

-- Table: tools.tool_versions --------------------------------------------------
CREATE TABLE IF NOT EXISTS tools.tool_versions (
    id                      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    tool_id                 UUID        NOT NULL,
    version_number          INTEGER     NOT NULL,
    definition              JSONB       NOT NULL DEFAULT '{}'::jsonb,
    input_schema            JSONB       NOT NULL DEFAULT '{}'::jsonb,
    output_schema           JSONB       NOT NULL DEFAULT '{}'::jsonb,
    test_cases              JSONB       NOT NULL DEFAULT '[]'::jsonb,
    security_scan_result    JSONB,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_tool_versions_tool_id
        FOREIGN KEY (tool_id) REFERENCES tools.tools (id) ON DELETE CASCADE,
    CONSTRAINT uq_tool_versions_tool_version UNIQUE (tool_id, version_number),
    CONSTRAINT chk_tool_versions_version_number CHECK (version_number >= 1)
);

CREATE INDEX IF NOT EXISTS idx_tool_versions_tool_id     ON tools.tool_versions (tool_id);
CREATE INDEX IF NOT EXISTS idx_tool_versions_created_at  ON tools.tool_versions (created_at);

-- Deferred FK: tools.tools.current_version_id -> tools.tool_versions.id
DO $$ BEGIN
    ALTER TABLE tools.tools
        ADD CONSTRAINT fk_tools_current_version_id
        FOREIGN KEY (current_version_id) REFERENCES tools.tool_versions (id)
        ON DELETE SET NULL;
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- Table: tools.tool_approvals -------------------------------------------------
CREATE TABLE IF NOT EXISTS tools.tool_approvals (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    tool_id         UUID        NOT NULL,
    version_id      UUID        NOT NULL,
    submitted_by    UUID        NOT NULL,
    reviewer_id     UUID,
    status          tools.approval_status NOT NULL DEFAULT 'pending',
    review_comment  TEXT,
    submitted_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    reviewed_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_tool_approvals_tool_id
        FOREIGN KEY (tool_id) REFERENCES tools.tools (id) ON DELETE CASCADE,
    CONSTRAINT fk_tool_approvals_version_id
        FOREIGN KEY (version_id) REFERENCES tools.tool_versions (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_tool_approvals_tool_id      ON tools.tool_approvals (tool_id);
CREATE INDEX IF NOT EXISTS idx_tool_approvals_version_id   ON tools.tool_approvals (version_id);
CREATE INDEX IF NOT EXISTS idx_tool_approvals_submitted_by ON tools.tool_approvals (submitted_by);
CREATE INDEX IF NOT EXISTS idx_tool_approvals_reviewer_id  ON tools.tool_approvals (reviewer_id);
CREATE INDEX IF NOT EXISTS idx_tool_approvals_status       ON tools.tool_approvals (status);

CREATE INDEX IF NOT EXISTS idx_tool_approvals_pending
    ON tools.tool_approvals (submitted_at)
    WHERE status = 'pending';

DROP TRIGGER IF EXISTS trg_tool_approvals_updated_at ON tools.tool_approvals;
CREATE TRIGGER trg_tool_approvals_updated_at
    BEFORE UPDATE ON tools.tool_approvals
    FOR EACH ROW EXECUTE FUNCTION tools.set_updated_at();

COMMIT;
