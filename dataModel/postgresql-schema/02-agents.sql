-- =============================================================================
-- Agent2TheWorld Platform — Agents Schema
-- Schema: agents
-- Owner Service: Agent Management Service
-- Tables: agents, agent_harnesses, agent_skill_bindings, agent_templates
-- =============================================================================

BEGIN;

-- ---------------------------------------------------------------------------
-- Schema
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS agents;

-- ---------------------------------------------------------------------------
-- Trigger helper
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION agents.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------------
-- ENUMs
-- ---------------------------------------------------------------------------
CREATE TYPE agents.agent_role_type AS ENUM (
    'data_analyst',
    'software_engineer',
    'test_engineer',
    'business_analyst',
    'custom'
);

CREATE TYPE agents.agent_status AS ENUM (
    'draft',
    'ready',
    'running',
    'error',
    'disabled'
);

-- ---------------------------------------------------------------------------
-- Table: agents
-- ---------------------------------------------------------------------------
CREATE TABLE agents.agents (
    id                      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                 UUID        NOT NULL,                 -- FK: identity.users (app-layer)
    name                    VARCHAR(200) NOT NULL,
    description             TEXT        NOT NULL DEFAULT '',
    role_type               agents.agent_role_type NOT NULL DEFAULT 'custom',
    model_id                VARCHAR(200) NOT NULL,
    system_prompt           TEXT        NOT NULL DEFAULT '',
    workload_identity_id    VARCHAR(300),
    status                  agents.agent_status NOT NULL DEFAULT 'draft',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_agents_name_len    CHECK (char_length(name) >= 1 AND char_length(name) <= 200),
    CONSTRAINT chk_agents_model_id_len CHECK (char_length(model_id) >= 1 AND char_length(model_id) <= 200)
);

COMMENT ON TABLE  agents.agents                     IS 'Individual AI assistant agents owned by platform users.';
COMMENT ON COLUMN agents.agents.user_id             IS 'Owner. FK: identity.users (app-layer).';
COMMENT ON COLUMN agents.agents.model_id            IS 'Amazon Bedrock model identifier, e.g. "anthropic.claude-3-sonnet".';
COMMENT ON COLUMN agents.agents.workload_identity_id IS 'AgentCore Workload Identity reference for runtime auth.';

CREATE INDEX idx_agents_user_id    ON agents.agents (user_id);
CREATE INDEX idx_agents_status     ON agents.agents (status);
CREATE INDEX idx_agents_role_type  ON agents.agents (role_type);
CREATE INDEX idx_agents_created_at ON agents.agents (created_at);
CREATE INDEX idx_agents_user_status ON agents.agents (user_id, status);

CREATE TRIGGER trg_agents_updated_at
    BEFORE UPDATE ON agents.agents
    FOR EACH ROW EXECUTE FUNCTION agents.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: agent_harnesses (1:1 with agents)
-- ---------------------------------------------------------------------------
CREATE TABLE agents.agent_harnesses (
    agent_id        UUID        PRIMARY KEY,
    input_spec      JSONB       NOT NULL DEFAULT '{}'::jsonb,
    output_spec     JSONB       NOT NULL DEFAULT '{}'::jsonb,
    tool_failure    JSONB       NOT NULL DEFAULT '{}'::jsonb,
    timeout         JSONB       NOT NULL DEFAULT '{}'::jsonb,
    boundaries      JSONB       NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_agent_harnesses_agent_id
        FOREIGN KEY (agent_id) REFERENCES agents.agents (id) ON DELETE CASCADE
);

COMMENT ON TABLE  agents.agent_harnesses            IS 'Per-agent harness: input/output specs, timeouts, behavioral boundaries.';
COMMENT ON COLUMN agents.agent_harnesses.input_spec  IS '{ format, max_length, required_fields, validation_rules }.';
COMMENT ON COLUMN agents.agent_harnesses.output_spec IS '{ format, max_length, required_fields, template }.';
COMMENT ON COLUMN agents.agent_harnesses.tool_failure IS '{ max_retries, retry_interval_ms, fallback_strategy }.';
COMMENT ON COLUMN agents.agent_harnesses.timeout     IS '{ step_timeout_ms, total_timeout_ms }.';
COMMENT ON COLUMN agents.agent_harnesses.boundaries  IS '{ prohibited_actions[], resource_whitelist[] }.';

CREATE INDEX idx_agent_harnesses_input_spec  ON agents.agent_harnesses USING GIN (input_spec);
CREATE INDEX idx_agent_harnesses_boundaries  ON agents.agent_harnesses USING GIN (boundaries);

CREATE TRIGGER trg_agent_harnesses_updated_at
    BEFORE UPDATE ON agents.agent_harnesses
    FOR EACH ROW EXECUTE FUNCTION agents.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: agent_skill_bindings (many-to-many: agent <-> skill)
-- ---------------------------------------------------------------------------
CREATE TABLE agents.agent_skill_bindings (
    agent_id    UUID        NOT NULL,
    skill_id    UUID        NOT NULL,                             -- FK: skills.skills (app-layer)
    bound_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_agent_skill_bindings PRIMARY KEY (agent_id, skill_id),
    CONSTRAINT fk_agent_skill_bindings_agent_id
        FOREIGN KEY (agent_id) REFERENCES agents.agents (id) ON DELETE CASCADE
);

COMMENT ON TABLE  agents.agent_skill_bindings           IS 'Junction table: binds skills to agents.';
COMMENT ON COLUMN agents.agent_skill_bindings.skill_id  IS 'FK: skills.skills (app-layer).';

CREATE INDEX idx_agent_skill_bindings_skill_id ON agents.agent_skill_bindings (skill_id);
CREATE INDEX idx_agent_skill_bindings_agent_id ON agents.agent_skill_bindings (agent_id);

-- ---------------------------------------------------------------------------
-- Table: agent_templates
-- ---------------------------------------------------------------------------
CREATE TABLE agents.agent_templates (
    id                      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name                    VARCHAR(200) NOT NULL,
    role_type               agents.agent_role_type NOT NULL,
    default_system_prompt   TEXT        NOT NULL DEFAULT '',
    recommended_skill_ids   UUID[]      NOT NULL DEFAULT '{}',    -- FK: skills.skills (app-layer, array)
    recommended_tools       TEXT[]      NOT NULL DEFAULT '{}',
    default_harness         JSONB       NOT NULL DEFAULT '{}'::jsonb,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_agent_templates_name      UNIQUE (name),
    CONSTRAINT chk_agent_templates_name_len CHECK (char_length(name) >= 1 AND char_length(name) <= 200)
);

COMMENT ON TABLE  agents.agent_templates                      IS 'Predefined agent role templates (Data Analyst, Software Engineer, etc.).';
COMMENT ON COLUMN agents.agent_templates.recommended_skill_ids IS 'Array of skill UUIDs. FK: skills.skills (app-layer).';
COMMENT ON COLUMN agents.agent_templates.default_harness       IS 'Default harness JSONB mirroring agent_harnesses structure.';

CREATE INDEX idx_agent_templates_role_type ON agents.agent_templates (role_type);

CREATE TRIGGER trg_agent_templates_updated_at
    BEFORE UPDATE ON agents.agent_templates
    FOR EACH ROW EXECUTE FUNCTION agents.set_updated_at();

COMMIT;
