-- =============================================================================
-- Agent2TheWorld Platform — Tools Schema
-- Schema: tools
-- Owner Service: Tool Registry Service
-- Tables: tools, tool_versions, tool_approvals
-- =============================================================================

BEGIN;

-- ---------------------------------------------------------------------------
-- Extension: pg_trgm (required for trigram-based full-text search indexes)
-- ---------------------------------------------------------------------------
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ---------------------------------------------------------------------------
-- Schema
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS tools;

-- ---------------------------------------------------------------------------
-- Trigger helper
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION tools.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------------
-- ENUMs
-- ---------------------------------------------------------------------------
CREATE TYPE tools.tool_type AS ENUM (
    'api_call',
    'code_execution',
    'data_query',
    'file_operation',
    'composite'
);

CREATE TYPE tools.tool_source AS ENUM (
    'system',
    'organization',
    'user'
);

CREATE TYPE tools.tool_security_level AS ENUM (
    'public',
    'internal',
    'confidential'
);

CREATE TYPE tools.tool_status AS ENUM (
    'draft',
    'pending_approval',
    'approved',
    'published',
    'delisted'
);

CREATE TYPE tools.approval_status AS ENUM (
    'pending',
    'approved',
    'rejected',
    'changes_requested'
);

-- ---------------------------------------------------------------------------
-- Table: tools
-- ---------------------------------------------------------------------------
CREATE TABLE tools.tools (
    id                      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name                    VARCHAR(255) NOT NULL,
    description             TEXT        NOT NULL DEFAULT '',
    category                VARCHAR(128) NOT NULL DEFAULT '',
    tool_type               tools.tool_type NOT NULL,
    source                  tools.tool_source NOT NULL DEFAULT 'user',
    owner_id                UUID        NOT NULL,                 -- FK: identity.users (app-layer)
    scope                   JSONB       NOT NULL DEFAULT '{}'::jsonb,
    security_level          tools.tool_security_level NOT NULL DEFAULT 'internal',
    status                  tools.tool_status NOT NULL DEFAULT 'draft',
    compatible_role_types   TEXT[]      NOT NULL DEFAULT '{}',
    endpoint_config         JSONB       NOT NULL DEFAULT '{}'::jsonb,
    current_version_id      UUID,                                 -- FK: tools.tool_versions (deferred below)
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_tools_name_len      CHECK (char_length(name) >= 1 AND char_length(name) <= 255),
    CONSTRAINT chk_tools_category_len  CHECK (char_length(category) <= 128)
);

COMMENT ON TABLE  tools.tools              IS 'Central tool registry: system-preset, org-distributed, and user-created AgentCore gateway tools.';
COMMENT ON COLUMN tools.tools.owner_id     IS 'Creator. FK: identity.users (app-layer).';
COMMENT ON COLUMN tools.tools.scope        IS '{ departments: [], role_types: [] } — who can see/use this tool.';
COMMENT ON COLUMN tools.tools.compatible_role_types IS 'Agent role types this tool is compatible with.';
COMMENT ON COLUMN tools.tools.endpoint_config IS '{ url, method, headers, auth_type } — AgentCore gateway endpoint configuration.';

CREATE INDEX idx_tools_owner_id          ON tools.tools (owner_id);
CREATE INDEX idx_tools_status            ON tools.tools (status);
CREATE INDEX idx_tools_source            ON tools.tools (source);
CREATE INDEX idx_tools_tool_type         ON tools.tools (tool_type);
CREATE INDEX idx_tools_category          ON tools.tools (category);
CREATE INDEX idx_tools_current_version   ON tools.tools (current_version_id);
CREATE INDEX idx_tools_created_at        ON tools.tools (created_at);
CREATE INDEX idx_tools_scope             ON tools.tools USING GIN (scope);
CREATE INDEX idx_tools_endpoint_config   ON tools.tools USING GIN (endpoint_config);

-- Full-text search support (pg_trgm)
CREATE INDEX idx_tools_name_trgm         ON tools.tools USING GIN (name gin_trgm_ops);
CREATE INDEX idx_tools_description_trgm  ON tools.tools USING GIN (description gin_trgm_ops);

CREATE TRIGGER trg_tools_updated_at
    BEFORE UPDATE ON tools.tools
    FOR EACH ROW EXECUTE FUNCTION tools.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: tool_versions
-- ---------------------------------------------------------------------------
CREATE TABLE tools.tool_versions (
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

COMMENT ON TABLE  tools.tool_versions                    IS 'Immutable tool version snapshots.';
COMMENT ON COLUMN tools.tool_versions.definition         IS '{ api_config?, code_artifact_s3_key?, prompt_template? }.';
COMMENT ON COLUMN tools.tool_versions.security_scan_result IS 'Per-stage pass/fail from SAST, dependency scan, sandbox exec, behavioral analysis.';

CREATE INDEX idx_tool_versions_tool_id      ON tools.tool_versions (tool_id);
CREATE INDEX idx_tool_versions_created_at   ON tools.tool_versions (created_at);

-- Now add the deferred FK from tools.current_version_id → tool_versions
ALTER TABLE tools.tools
    ADD CONSTRAINT fk_tools_current_version_id
    FOREIGN KEY (current_version_id) REFERENCES tools.tool_versions (id)
    ON DELETE SET NULL;

-- ---------------------------------------------------------------------------
-- Table: tool_approvals
-- ---------------------------------------------------------------------------
CREATE TABLE tools.tool_approvals (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    tool_id         UUID        NOT NULL,
    version_id      UUID        NOT NULL,
    submitted_by    UUID        NOT NULL,                         -- FK: identity.users (app-layer)
    reviewer_id     UUID,                                         -- FK: identity.users (app-layer)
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

COMMENT ON TABLE  tools.tool_approvals               IS 'Approval workflow records for user-submitted tools.';
COMMENT ON COLUMN tools.tool_approvals.submitted_by  IS 'FK: identity.users (app-layer).';
COMMENT ON COLUMN tools.tool_approvals.reviewer_id   IS 'FK: identity.users (app-layer). NULL until a reviewer picks it up.';

CREATE INDEX idx_tool_approvals_tool_id     ON tools.tool_approvals (tool_id);
CREATE INDEX idx_tool_approvals_version_id  ON tools.tool_approvals (version_id);
CREATE INDEX idx_tool_approvals_submitted_by ON tools.tool_approvals (submitted_by);
CREATE INDEX idx_tool_approvals_reviewer_id  ON tools.tool_approvals (reviewer_id);
CREATE INDEX idx_tool_approvals_status       ON tools.tool_approvals (status);

-- Partial index for the approval queue: only pending items
CREATE INDEX idx_tool_approvals_pending
    ON tools.tool_approvals (submitted_at)
    WHERE status = 'pending';

CREATE TRIGGER trg_tool_approvals_updated_at
    BEFORE UPDATE ON tools.tool_approvals
    FOR EACH ROW EXECUTE FUNCTION tools.set_updated_at();

COMMIT;
