-- =============================================================================
-- Agent2TheWorld Platform — Generator Schema
-- Schema: generator
-- Owner Service: System Generator Service
-- Tables: expert_agent_configs, generation_sessions, system_proposals
-- =============================================================================

BEGIN;

-- ---------------------------------------------------------------------------
-- Schema
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS generator;

-- ---------------------------------------------------------------------------
-- Trigger helper
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION generator.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------------
-- ENUMs
-- ---------------------------------------------------------------------------
CREATE TYPE generator.session_status AS ENUM (
    'active',
    'completed',
    'abandoned'
);

CREATE TYPE generator.system_type AS ENUM (
    'multi_agent',
    'workflow',
    'hybrid'
);

CREATE TYPE generator.proposal_status AS ENUM (
    'draft',
    'confirmed',
    'building',
    'deployed',
    'failed'
);

-- ---------------------------------------------------------------------------
-- Table: expert_agent_configs (1:1 with workspaces)
-- ---------------------------------------------------------------------------
CREATE TABLE generator.expert_agent_configs (
    workspace_id    UUID        PRIMARY KEY,                      -- FK: workspaces.workspaces (app-layer)
    model_id        VARCHAR(200) NOT NULL,
    system_prompt   TEXT        NOT NULL DEFAULT '',
    resource_scope  JSONB       NOT NULL DEFAULT '{}'::jsonb,
    temperature     REAL        NOT NULL DEFAULT 0.7,
    max_tokens      INTEGER     NOT NULL DEFAULT 4096,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_expert_agent_configs_model_id_len CHECK (char_length(model_id) >= 1 AND char_length(model_id) <= 200),
    CONSTRAINT chk_expert_agent_configs_temperature  CHECK (temperature >= 0.0 AND temperature <= 2.0),
    CONSTRAINT chk_expert_agent_configs_max_tokens   CHECK (max_tokens >= 1 AND max_tokens <= 1000000)
);

COMMENT ON TABLE  generator.expert_agent_configs               IS 'Per-workspace config for the Expert Agent that drives system generation.';
COMMENT ON COLUMN generator.expert_agent_configs.workspace_id  IS 'FK: workspaces.workspaces (app-layer).';
COMMENT ON COLUMN generator.expert_agent_configs.resource_scope IS '{ mob_ids: [], kb_ids: [], tool_scopes: [] }.';
COMMENT ON COLUMN generator.expert_agent_configs.temperature   IS 'LLM sampling temperature (0.0 = deterministic, 2.0 = max creativity).';

CREATE TRIGGER trg_expert_agent_configs_updated_at
    BEFORE UPDATE ON generator.expert_agent_configs
    FOR EACH ROW EXECUTE FUNCTION generator.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: system_proposals
-- (Created before generation_sessions so sessions can reference proposals)
-- ---------------------------------------------------------------------------
CREATE TABLE generator.system_proposals (
    id                  UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id        UUID        NOT NULL,                     -- FK: workspaces.workspaces (app-layer)
    session_id          UUID,                                     -- FK: generator.generation_sessions (deferred below)
    version             INTEGER     NOT NULL DEFAULT 1,
    parent_version_id   UUID,
    system_type         generator.system_type NOT NULL DEFAULT 'multi_agent',
    architecture        JSONB       NOT NULL DEFAULT '{}'::jsonb,
    orchestration_plan  JSONB       NOT NULL DEFAULT '{}'::jsonb,
    resource_estimate   JSONB       NOT NULL DEFAULT '{}'::jsonb,
    status              generator.proposal_status NOT NULL DEFAULT 'draft',
    spec_s3_key         VARCHAR(1024),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    confirmed_at        TIMESTAMPTZ,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_system_proposals_parent_version_id
        FOREIGN KEY (parent_version_id) REFERENCES generator.system_proposals (id) ON DELETE SET NULL,
    CONSTRAINT chk_system_proposals_version CHECK (version >= 1)
);

COMMENT ON TABLE  generator.system_proposals                    IS 'Versioned AI system design proposals produced by the Expert Agent.';
COMMENT ON COLUMN generator.system_proposals.workspace_id       IS 'FK: workspaces.workspaces (app-layer).';
COMMENT ON COLUMN generator.system_proposals.parent_version_id  IS 'Self-FK for iteration lineage.';
COMMENT ON COLUMN generator.system_proposals.architecture       IS 'Topology graph: { nodes: [...], edges: [...], groups: [...] }.';
COMMENT ON COLUMN generator.system_proposals.orchestration_plan IS 'MOB assignments, I/O definitions per stage.';
COMMENT ON COLUMN generator.system_proposals.resource_estimate  IS '{ tokens, execution_time, tools, cost }.';
COMMENT ON COLUMN generator.system_proposals.spec_s3_key        IS 'S3 key for exported JSON/YAML specification.';

CREATE INDEX idx_system_proposals_workspace_id    ON generator.system_proposals (workspace_id);
CREATE INDEX idx_system_proposals_session_id      ON generator.system_proposals (session_id);
CREATE INDEX idx_system_proposals_status          ON generator.system_proposals (status);
CREATE INDEX idx_system_proposals_parent_version  ON generator.system_proposals (parent_version_id);
CREATE INDEX idx_system_proposals_created_at      ON generator.system_proposals (created_at);
CREATE INDEX idx_system_proposals_architecture    ON generator.system_proposals USING GIN (architecture);

-- Partial index: proposals awaiting build
CREATE INDEX idx_system_proposals_building
    ON generator.system_proposals (created_at)
    WHERE status = 'building';

CREATE TRIGGER trg_system_proposals_updated_at
    BEFORE UPDATE ON generator.system_proposals
    FOR EACH ROW EXECUTE FUNCTION generator.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: generation_sessions
-- ---------------------------------------------------------------------------
CREATE TABLE generator.generation_sessions (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID        NOT NULL,                         -- FK: workspaces.workspaces (app-layer)
    user_id         UUID        NOT NULL,                         -- FK: identity.users (app-layer)
    status          generator.session_status NOT NULL DEFAULT 'active',
    messages        JSONB       NOT NULL DEFAULT '[]'::jsonb,
    proposal_id     UUID,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_generation_sessions_proposal_id
        FOREIGN KEY (proposal_id) REFERENCES generator.system_proposals (id) ON DELETE SET NULL
);

COMMENT ON TABLE  generator.generation_sessions              IS 'Multi-turn LLM chat sessions for system design generation.';
COMMENT ON COLUMN generator.generation_sessions.workspace_id IS 'FK: workspaces.workspaces (app-layer).';
COMMENT ON COLUMN generator.generation_sessions.user_id      IS 'FK: identity.users (app-layer).';
COMMENT ON COLUMN generator.generation_sessions.messages     IS 'Conversation history JSONB array.';

CREATE INDEX idx_generation_sessions_workspace_id ON generator.generation_sessions (workspace_id);
CREATE INDEX idx_generation_sessions_user_id      ON generator.generation_sessions (user_id);
CREATE INDEX idx_generation_sessions_status       ON generator.generation_sessions (status);
CREATE INDEX idx_generation_sessions_proposal_id  ON generator.generation_sessions (proposal_id);
CREATE INDEX idx_generation_sessions_created_at   ON generator.generation_sessions (created_at);

-- Partial index: active sessions
CREATE INDEX idx_generation_sessions_active
    ON generator.generation_sessions (workspace_id, created_at)
    WHERE status = 'active';

CREATE TRIGGER trg_generation_sessions_updated_at
    BEFORE UPDATE ON generator.generation_sessions
    FOR EACH ROW EXECUTE FUNCTION generator.set_updated_at();

-- Now add the deferred FK from system_proposals.session_id → generation_sessions
ALTER TABLE generator.system_proposals
    ADD CONSTRAINT fk_system_proposals_session_id
    FOREIGN KEY (session_id) REFERENCES generator.generation_sessions (id)
    ON DELETE SET NULL;

COMMIT;
