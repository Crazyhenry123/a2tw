-- Migration 020: Dept-admin Workstation tables
--
-- Adds:
--   * governance.department_knowledge_bases (backfills latent bug — defined in
--     init-schemas.sql but never migrated, so DBs built migration-only lack it)
--   * knowledge.kb_data_sources (Bedrock KB data-source registrations)
--   * knowledge.kb_bedrock_ingestion_jobs (ingestion job history)
--   * tools.tool_code_artifacts (zipped source for lambda tools)
--   * tools.tool_lambda_deployments (CodeBuild + Lambda deploy state)
--   * tools.tool_coding_sessions (NLP coding agent sessions)
--   * tools.tool_test_runs (playground invoke history)
--
-- Idempotent: safe to re-run on any DB (fresh init-schemas, prior migration,
-- or partially-migrated). All CREATE uses IF NOT EXISTS; ALTERs guarded.

BEGIN;

-- ---------------------------------------------------------------------------
-- Prereq: governance schema + set_updated_at (may be absent on migration-only DBs)
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS governance;

CREATE OR REPLACE FUNCTION governance.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------------
-- governance.department_knowledge_bases (backfill from init-schemas.sql:1853)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS governance.department_knowledge_bases (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    department      VARCHAR(200) NOT NULL,
    name            VARCHAR(256) NOT NULL,
    description     TEXT,
    source_type     VARCHAR(50) NOT NULL,
    source_config   JSONB       NOT NULL DEFAULT '{}'::jsonb,
    status          VARCHAR(20) NOT NULL DEFAULT 'draft',
    created_by      UUID        NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_dept_kb_source CHECK (source_type IN ('s3', 'manual', 'bedrock_kb', 'url')),
    CONSTRAINT chk_dept_kb_status CHECK (status IN ('draft', 'published', 'archived'))
);

CREATE INDEX IF NOT EXISTS idx_dept_kb_department
    ON governance.department_knowledge_bases (department);

CREATE INDEX IF NOT EXISTS idx_dept_kb_department_status
    ON governance.department_knowledge_bases (department, status);

DROP TRIGGER IF EXISTS trg_dept_kb_updated_at
    ON governance.department_knowledge_bases;
CREATE TRIGGER trg_dept_kb_updated_at
    BEFORE UPDATE ON governance.department_knowledge_bases
    FOR EACH ROW EXECUTE FUNCTION governance.set_updated_at();

-- ---------------------------------------------------------------------------
-- Bedrock KB integration tables (knowledge schema)
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS knowledge;

CREATE OR REPLACE FUNCTION knowledge.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Backfill knowledge.knowledge_bases (canonical def in
-- dataModel/postgresql-schema/09-knowledge.sql but never migrated — same class
-- of latent bug as governance.department_knowledge_bases).
DO $$ BEGIN
    CREATE TYPE knowledge.knowledge_base_status AS ENUM (
        'draft', 'indexing', 'ready', 'error', 'published'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE knowledge.kb_owner_type AS ENUM ('user', 'organization');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE knowledge.kb_source_type AS ENUM (
        's3_path', 'manual_upload', 'bedrock_kb'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- Extend kb_source_type with 'kendra' (separate managed-retrieval path, not a Bedrock KB).
-- ALTER TYPE ADD VALUE must run outside transactions; deferred to bottom of file.

CREATE TABLE IF NOT EXISTS knowledge.knowledge_bases (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id        UUID        NOT NULL,
    owner_type      knowledge.kb_owner_type NOT NULL,
    name            VARCHAR(255) NOT NULL,
    description     TEXT        NOT NULL DEFAULT '',
    category        VARCHAR(100) NOT NULL DEFAULT '',
    source_type     knowledge.kb_source_type NOT NULL,
    source_config   JSONB       NOT NULL DEFAULT '{}'::jsonb,
    scope           JSONB,
    status          knowledge.knowledge_base_status NOT NULL DEFAULT 'draft',
    document_count  INTEGER     NOT NULL DEFAULT 0,
    bedrock_kb_id   VARCHAR(255),
    last_indexed_at TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_knowledge_bases_name_len     CHECK (char_length(name) >= 1 AND char_length(name) <= 255),
    CONSTRAINT chk_knowledge_bases_category_len CHECK (char_length(category) <= 100),
    CONSTRAINT chk_knowledge_bases_doc_count    CHECK (document_count >= 0)
);

CREATE INDEX IF NOT EXISTS idx_knowledge_bases_owner_id     ON knowledge.knowledge_bases (owner_id);
CREATE INDEX IF NOT EXISTS idx_knowledge_bases_status       ON knowledge.knowledge_bases (status);
CREATE INDEX IF NOT EXISTS idx_knowledge_bases_category     ON knowledge.knowledge_bases (category);
CREATE INDEX IF NOT EXISTS idx_knowledge_bases_owner_status ON knowledge.knowledge_bases (owner_type, status);
CREATE INDEX IF NOT EXISTS idx_knowledge_bases_scope        ON knowledge.knowledge_bases USING GIN (scope);

DROP TRIGGER IF EXISTS trg_knowledge_bases_updated_at ON knowledge.knowledge_bases;
CREATE TRIGGER trg_knowledge_bases_updated_at
    BEFORE UPDATE ON knowledge.knowledge_bases
    FOR EACH ROW EXECUTE FUNCTION knowledge.set_updated_at();

DO $$ BEGIN
    CREATE TYPE knowledge.kb_vector_store_type AS ENUM (
        's3_vectors', 'opensearch_serverless', 'aurora_pgvector', 'kendra'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE knowledge.kb_data_source_type AS ENUM ('s3');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE knowledge.ingestion_job_status AS ENUM (
        'starting', 'in_progress', 'complete', 'failed'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- Extend knowledge.knowledge_bases with Bedrock build fields.
-- dept_kb_id links a global knowledge_base row to its dept governance row.
DO $$ BEGIN
    ALTER TABLE knowledge.knowledge_bases
        ADD COLUMN IF NOT EXISTS vector_store_type knowledge.kb_vector_store_type,
        ADD COLUMN IF NOT EXISTS vector_store_config JSONB NOT NULL DEFAULT '{}'::jsonb,
        ADD COLUMN IF NOT EXISTS bedrock_kb_arn TEXT,
        ADD COLUMN IF NOT EXISTS embedding_model_arn TEXT,
        ADD COLUMN IF NOT EXISTS kendra_index_id VARCHAR(128),
        ADD COLUMN IF NOT EXISTS dept_kb_id UUID;
EXCEPTION WHEN undefined_table THEN NULL; END $$;

DO $$ BEGIN
    ALTER TABLE knowledge.knowledge_bases
        ADD CONSTRAINT fk_kb_dept_kb
            FOREIGN KEY (dept_kb_id)
            REFERENCES governance.department_knowledge_bases (id)
            ON DELETE SET NULL;
EXCEPTION
    WHEN duplicate_object THEN NULL;
    WHEN undefined_table THEN NULL;
END $$;

-- Data sources registered against a Bedrock KB (or Kendra index).
CREATE TABLE IF NOT EXISTS knowledge.kb_data_sources (
    id                      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    kb_id                   UUID        NOT NULL,
    source_type             knowledge.kb_data_source_type NOT NULL DEFAULT 's3',
    bedrock_data_source_id  VARCHAR(255),
    name                    VARCHAR(255) NOT NULL,
    s3_bucket               VARCHAR(255) NOT NULL,
    s3_prefix               VARCHAR(1024) NOT NULL DEFAULT '',
    inclusion_prefixes      TEXT[]      NOT NULL DEFAULT '{}',
    exclusion_prefixes      TEXT[]      NOT NULL DEFAULT '{}',
    chunking_config         JSONB       NOT NULL DEFAULT '{}'::jsonb,
    parsing_config          JSONB       NOT NULL DEFAULT '{}'::jsonb,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_kb_data_sources_kb_id
        FOREIGN KEY (kb_id) REFERENCES knowledge.knowledge_bases (id) ON DELETE CASCADE,
    CONSTRAINT chk_kb_data_sources_bucket_len CHECK (char_length(s3_bucket) BETWEEN 3 AND 255)
);

CREATE INDEX IF NOT EXISTS idx_kb_data_sources_kb_id
    ON knowledge.kb_data_sources (kb_id);
CREATE INDEX IF NOT EXISTS idx_kb_data_sources_bedrock_id
    ON knowledge.kb_data_sources (bedrock_data_source_id);
-- Covers the hot join pattern in kb_build_service.start_ingestion_job:
-- WHERE kb_id = :kb AND data_source_id = :ds. Without this, the planner
-- falls back to idx_kb_data_sources_kb_id + heap filter.
CREATE INDEX IF NOT EXISTS idx_kb_data_sources_kb_bedrock
    ON knowledge.kb_data_sources (kb_id, bedrock_data_source_id);

DROP TRIGGER IF EXISTS trg_kb_data_sources_updated_at
    ON knowledge.kb_data_sources;
CREATE TRIGGER trg_kb_data_sources_updated_at
    BEFORE UPDATE ON knowledge.kb_data_sources
    FOR EACH ROW EXECUTE FUNCTION knowledge.set_updated_at();

-- Bedrock KB ingestion job history (one row per sync).
CREATE TABLE IF NOT EXISTS knowledge.kb_bedrock_ingestion_jobs (
    id                      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    kb_id                   UUID        NOT NULL,
    data_source_id          UUID        NOT NULL,
    bedrock_ingestion_job_id VARCHAR(255),
    status                  knowledge.ingestion_job_status NOT NULL DEFAULT 'starting',
    statistics              JSONB       NOT NULL DEFAULT '{}'::jsonb,
    failure_reasons         TEXT[]      NOT NULL DEFAULT '{}',
    started_by              UUID        NOT NULL,
    started_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at            TIMESTAMPTZ,

    CONSTRAINT fk_kb_ingestion_kb_id
        FOREIGN KEY (kb_id) REFERENCES knowledge.knowledge_bases (id) ON DELETE CASCADE,
    CONSTRAINT fk_kb_ingestion_data_source_id
        FOREIGN KEY (data_source_id) REFERENCES knowledge.kb_data_sources (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_kb_ingestion_kb_id
    ON knowledge.kb_bedrock_ingestion_jobs (kb_id);
CREATE INDEX IF NOT EXISTS idx_kb_ingestion_status
    ON knowledge.kb_bedrock_ingestion_jobs (status);
CREATE INDEX IF NOT EXISTS idx_kb_ingestion_started_at
    ON knowledge.kb_bedrock_ingestion_jobs (started_at DESC);

-- ---------------------------------------------------------------------------
-- tools: lambda code artifacts, deployments, coding sessions, test runs
-- ---------------------------------------------------------------------------

DO $$ BEGIN
    CREATE TYPE tools.code_artifact_source AS ENUM (
        'coding_agent', 'manual_edit', 'zip_upload'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE tools.lambda_deploy_status AS ENUM (
        'pending', 'building', 'deploying', 'succeeded', 'failed', 'cancelled'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE tools.coding_session_status AS ENUM (
        'active', 'committed', 'abandoned'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

DO $$ BEGIN
    CREATE TYPE tools.test_run_status AS ENUM (
        'running', 'succeeded', 'failed', 'timed_out'
    );
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- Code artifacts — one row per version draft (zip of source tree).
CREATE TABLE IF NOT EXISTS tools.tool_code_artifacts (
    id                      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    tool_id                 UUID        NOT NULL,
    version_id              UUID,
    source                  tools.code_artifact_source NOT NULL,
    runtime                 VARCHAR(64) NOT NULL,
    handler                 VARCHAR(255) NOT NULL,
    s3_bucket               VARCHAR(255) NOT NULL,
    s3_key                  VARCHAR(1024) NOT NULL,
    source_sha256           CHAR(64)    NOT NULL,
    size_bytes              BIGINT      NOT NULL,
    file_manifest           JSONB       NOT NULL DEFAULT '[]'::jsonb,
    requirements_txt        TEXT,
    uploaded_by             UUID        NOT NULL,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_tool_code_artifacts_tool_id
        FOREIGN KEY (tool_id) REFERENCES tools.tools (id) ON DELETE CASCADE,
    CONSTRAINT fk_tool_code_artifacts_version_id
        FOREIGN KEY (version_id) REFERENCES tools.tool_versions (id) ON DELETE SET NULL,
    -- 262144000 = 250 MiB = Lambda unzipped-code size limit.
    -- Engine uses MAX_ARTIFACT_BYTES = 250 * 1024 * 1024 = same value.
    CONSTRAINT chk_tool_code_artifact_size CHECK (size_bytes >= 0 AND size_bytes <= 262144000),
    CONSTRAINT chk_tool_code_artifact_runtime
        CHECK (runtime IN ('python3.11', 'python3.12', 'python3.13', 'nodejs20.x', 'nodejs22.x'))
);

CREATE INDEX IF NOT EXISTS idx_tool_code_artifacts_tool_id
    ON tools.tool_code_artifacts (tool_id);
CREATE INDEX IF NOT EXISTS idx_tool_code_artifacts_version_id
    ON tools.tool_code_artifacts (version_id);
CREATE INDEX IF NOT EXISTS idx_tool_code_artifacts_sha256
    ON tools.tool_code_artifacts (source_sha256);

-- Lambda deployments — CodeBuild-per-tool state machine + resulting Lambda ARN.
CREATE TABLE IF NOT EXISTS tools.tool_lambda_deployments (
    id                          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    tool_id                     UUID        NOT NULL,
    version_id                  UUID        NOT NULL,
    artifact_id                 UUID        NOT NULL,
    codebuild_project_name      VARCHAR(255) NOT NULL,
    codebuild_build_id          VARCHAR(255),
    lambda_function_arn         TEXT,
    lambda_function_name        VARCHAR(255) NOT NULL,
    lambda_execution_role_arn   TEXT        NOT NULL,
    lambda_runtime              VARCHAR(64) NOT NULL,
    lambda_handler              VARCHAR(255) NOT NULL,
    lambda_timeout_seconds      INTEGER     NOT NULL DEFAULT 30,
    lambda_memory_mb            INTEGER     NOT NULL DEFAULT 512,
    lambda_env                  JSONB       NOT NULL DEFAULT '{}'::jsonb,
    status                      tools.lambda_deploy_status NOT NULL DEFAULT 'pending',
    error_message               TEXT,
    logs_tail                   TEXT,
    triggered_by                UUID        NOT NULL,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deployed_at                 TIMESTAMPTZ,

    CONSTRAINT fk_tld_tool_id
        FOREIGN KEY (tool_id) REFERENCES tools.tools (id) ON DELETE CASCADE,
    CONSTRAINT fk_tld_version_id
        FOREIGN KEY (version_id) REFERENCES tools.tool_versions (id) ON DELETE CASCADE,
    CONSTRAINT fk_tld_artifact_id
        FOREIGN KEY (artifact_id) REFERENCES tools.tool_code_artifacts (id) ON DELETE RESTRICT,
    CONSTRAINT chk_tld_timeout CHECK (lambda_timeout_seconds BETWEEN 1 AND 900),
    CONSTRAINT chk_tld_memory  CHECK (lambda_memory_mb BETWEEN 128 AND 10240)
);

CREATE INDEX IF NOT EXISTS idx_tld_tool_id       ON tools.tool_lambda_deployments (tool_id);
CREATE INDEX IF NOT EXISTS idx_tld_version_id    ON tools.tool_lambda_deployments (version_id);
CREATE INDEX IF NOT EXISTS idx_tld_status        ON tools.tool_lambda_deployments (status);
CREATE INDEX IF NOT EXISTS idx_tld_build_id      ON tools.tool_lambda_deployments (codebuild_build_id);
CREATE INDEX IF NOT EXISTS idx_tld_function_name ON tools.tool_lambda_deployments (lambda_function_name);

-- At most one in-flight deployment per (tool, artifact). Prevents two concurrent
-- POST /tool-deploy/deployments with identical payload from racing to clobber
-- the same Lambda function. Terminal statuses (succeeded/failed/cancelled) are
-- excluded so retries after a failure still work.
CREATE UNIQUE INDEX IF NOT EXISTS uq_tld_in_flight
    ON tools.tool_lambda_deployments (tool_id, artifact_id)
    WHERE status IN ('pending', 'building', 'deploying');

DROP TRIGGER IF EXISTS trg_tld_updated_at ON tools.tool_lambda_deployments;
CREATE TRIGGER trg_tld_updated_at
    BEFORE UPDATE ON tools.tool_lambda_deployments
    FOR EACH ROW EXECUTE FUNCTION tools.set_updated_at();

-- Coding agent sessions — NLP-to-code dialogues per tool.
-- workspace_s3_prefix is CONSTRAINED to match the row's id so no session can
-- reference another session's S3 prefix (defense-in-depth behind the API
-- scope checks in services/system_generator/app/routers/tool_coder.py).
CREATE TABLE IF NOT EXISTS tools.tool_coding_sessions (
    id                  UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    tool_id             UUID        NOT NULL,
    created_by          UUID        NOT NULL,
    status              tools.coding_session_status NOT NULL DEFAULT 'active',
    workspace_s3_bucket VARCHAR(255) NOT NULL,
    workspace_s3_prefix VARCHAR(1024) NOT NULL,
    committed_artifact_id UUID,
    last_message_at     TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_tcs_tool_id
        FOREIGN KEY (tool_id) REFERENCES tools.tools (id) ON DELETE CASCADE,
    CONSTRAINT fk_tcs_committed_artifact_id
        FOREIGN KEY (committed_artifact_id)
        REFERENCES tools.tool_code_artifacts (id) ON DELETE SET NULL,
    CONSTRAINT chk_tcs_prefix_matches_id
        CHECK (workspace_s3_prefix = 'tool-coder/' || id::text)
);

CREATE INDEX IF NOT EXISTS idx_tcs_tool_id    ON tools.tool_coding_sessions (tool_id);
CREATE INDEX IF NOT EXISTS idx_tcs_created_by ON tools.tool_coding_sessions (created_by);
CREATE INDEX IF NOT EXISTS idx_tcs_status     ON tools.tool_coding_sessions (status);

DROP TRIGGER IF EXISTS trg_tcs_updated_at ON tools.tool_coding_sessions;
CREATE TRIGGER trg_tcs_updated_at
    BEFORE UPDATE ON tools.tool_coding_sessions
    FOR EACH ROW EXECUTE FUNCTION tools.set_updated_at();

-- Coding session messages — append-only chat log + tool-use turns.
CREATE TABLE IF NOT EXISTS tools.tool_coding_messages (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id      UUID        NOT NULL,
    role            VARCHAR(16) NOT NULL,
    content         JSONB       NOT NULL,
    tool_use_id     VARCHAR(128),
    input_tokens    INTEGER,
    output_tokens   INTEGER,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_tcm_session_id
        FOREIGN KEY (session_id) REFERENCES tools.tool_coding_sessions (id) ON DELETE CASCADE,
    CONSTRAINT chk_tcm_role CHECK (role IN ('user', 'assistant', 'tool_result', 'system'))
);

CREATE INDEX IF NOT EXISTS idx_tcm_session_id_created
    ON tools.tool_coding_messages (session_id, created_at);

-- Test runs — playground lambda:Invoke history.
CREATE TABLE IF NOT EXISTS tools.tool_test_runs (
    id                      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    tool_id                 UUID        NOT NULL,
    deployment_id           UUID        NOT NULL,
    invoked_by              UUID        NOT NULL,
    request_payload         JSONB       NOT NULL,
    response_payload        JSONB,
    log_tail                TEXT,
    status                  tools.test_run_status NOT NULL DEFAULT 'running',
    error_type              VARCHAR(128),
    error_message           TEXT,
    duration_ms             INTEGER,
    billed_duration_ms      INTEGER,
    memory_used_mb          INTEGER,
    started_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at            TIMESTAMPTZ,

    CONSTRAINT fk_ttr_tool_id
        FOREIGN KEY (tool_id) REFERENCES tools.tools (id) ON DELETE CASCADE,
    CONSTRAINT fk_ttr_deployment_id
        FOREIGN KEY (deployment_id) REFERENCES tools.tool_lambda_deployments (id) ON DELETE CASCADE,
    CONSTRAINT chk_ttr_duration CHECK (duration_ms IS NULL OR duration_ms >= 0),
    CONSTRAINT chk_ttr_payload_size CHECK (pg_column_size(request_payload) <= 262144)
);

CREATE INDEX IF NOT EXISTS idx_ttr_tool_id      ON tools.tool_test_runs (tool_id);
CREATE INDEX IF NOT EXISTS idx_ttr_deployment   ON tools.tool_test_runs (deployment_id);
CREATE INDEX IF NOT EXISTS idx_ttr_invoked_by   ON tools.tool_test_runs (invoked_by);
CREATE INDEX IF NOT EXISTS idx_ttr_status       ON tools.tool_test_runs (status);
CREATE INDEX IF NOT EXISTS idx_ttr_started_at   ON tools.tool_test_runs (started_at DESC);

-- ---------------------------------------------------------------------------
-- Documentation comments: security + growth notes
-- ---------------------------------------------------------------------------
COMMENT ON COLUMN governance.department_knowledge_bases.source_config IS
    'Source-specific config (S3 bucket/prefix, Bedrock KB ID, etc.). '
    'WARNING: do not store plaintext credentials — use AWS Secrets Manager ARNs.';

COMMENT ON COLUMN tools.tool_lambda_deployments.lambda_env IS
    'Lambda environment variables. WARNING: do not store plaintext secrets — '
    'reference AWS Secrets Manager/Parameter Store ARNs instead.';

COMMENT ON TABLE knowledge.kb_bedrock_ingestion_jobs IS
    'Bedrock KB ingestion job history. TODO: add TTL/archival policy before GA.';

COMMENT ON TABLE tools.tool_lambda_deployments IS
    'Lambda deployment state machine (CodeBuild → Lambda). '
    'TODO: add TTL/archival policy before GA.';

COMMENT ON TABLE tools.tool_test_runs IS
    'Playground Lambda invoke history. TODO: add TTL/archival policy before GA.';

COMMIT;

-- ---------------------------------------------------------------------------
-- Post-commit: extend tools.tool_type enum with 'lambda'.
-- ALTER TYPE ... ADD VALUE must run outside the transaction above so later
-- statements can USE the new value, and older runners don't choke on it.
-- Idempotent via IF NOT EXISTS (Postgres 12+).
-- ---------------------------------------------------------------------------
ALTER TYPE tools.tool_type ADD VALUE IF NOT EXISTS 'lambda';
ALTER TYPE knowledge.kb_source_type ADD VALUE IF NOT EXISTS 'kendra';
