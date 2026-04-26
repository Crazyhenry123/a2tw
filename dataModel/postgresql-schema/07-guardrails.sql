-- =============================================================================
-- Agent2TheWorld Platform — Guardrails Schema
-- Schema: guardrails
-- Owner Service: Guardrail Service
-- Tables: guardrail_configs, guardrail_templates, guardrail_violations
-- =============================================================================

BEGIN;

-- ---------------------------------------------------------------------------
-- Schema
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS guardrails;

-- ---------------------------------------------------------------------------
-- Trigger helper
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION guardrails.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------------
-- ENUMs
-- ---------------------------------------------------------------------------
CREATE TYPE guardrails.owner_type AS ENUM (
    'user',
    'organization'
);

CREATE TYPE guardrails.scope_type AS ENUM (
    'input',
    'output',
    'behavioral'
);

-- ---------------------------------------------------------------------------
-- Table: guardrail_configs
-- ---------------------------------------------------------------------------
CREATE TABLE guardrails.guardrail_configs (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id        UUID        NOT NULL,                         -- FK: identity.users (app-layer), or org admin id
    owner_type      guardrails.owner_type NOT NULL DEFAULT 'user',
    scope_type      guardrails.scope_type NOT NULL,
    name            VARCHAR(200) NOT NULL,
    rules           JSONB       NOT NULL DEFAULT '{}'::jsonb,
    is_mandatory    BOOLEAN     NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_guardrail_configs_name_len CHECK (char_length(name) >= 1 AND char_length(name) <= 200)
);

COMMENT ON TABLE  guardrails.guardrail_configs              IS 'Guardrail rule definitions for input filtering, output review, and behavioral boundaries.';
COMMENT ON COLUMN guardrails.guardrail_configs.owner_id     IS 'FK: identity.users (app-layer) or org admin.';
COMMENT ON COLUMN guardrails.guardrail_configs.rules        IS 'JSONB rule payload; structure varies by scope_type (see component model for examples).';
COMMENT ON COLUMN guardrails.guardrail_configs.is_mandatory IS 'Org-level mandatory guardrails cannot be bypassed by users.';

CREATE INDEX idx_guardrail_configs_owner_id    ON guardrails.guardrail_configs (owner_id);
CREATE INDEX idx_guardrail_configs_owner_type  ON guardrails.guardrail_configs (owner_type);
CREATE INDEX idx_guardrail_configs_scope_type  ON guardrails.guardrail_configs (scope_type);
CREATE INDEX idx_guardrail_configs_mandatory   ON guardrails.guardrail_configs (is_mandatory) WHERE is_mandatory = TRUE;
CREATE INDEX idx_guardrail_configs_created_at  ON guardrails.guardrail_configs (created_at);
CREATE INDEX idx_guardrail_configs_rules       ON guardrails.guardrail_configs USING GIN (rules);

-- Composite: owner + scope for fast guardrail resolution
CREATE INDEX idx_guardrail_configs_owner_scope ON guardrails.guardrail_configs (owner_id, scope_type);

CREATE TRIGGER trg_guardrail_configs_updated_at
    BEFORE UPDATE ON guardrails.guardrail_configs
    FOR EACH ROW EXECUTE FUNCTION guardrails.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: guardrail_templates
-- ---------------------------------------------------------------------------
CREATE TABLE guardrails.guardrail_templates (
    id                  UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name                VARCHAR(200) NOT NULL,
    owner_id            UUID        NOT NULL,                     -- FK: identity.users (app-layer)
    owner_type          guardrails.owner_type NOT NULL DEFAULT 'user',
    is_mandatory        BOOLEAN     NOT NULL DEFAULT FALSE,
    input_rules         JSONB       NOT NULL DEFAULT '{}'::jsonb,
    output_rules        JSONB       NOT NULL DEFAULT '{}'::jsonb,
    behavioral_rules    JSONB       NOT NULL DEFAULT '{}'::jsonb,
    version             INTEGER     NOT NULL DEFAULT 1,
    reference_count     INTEGER     NOT NULL DEFAULT 0,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_guardrail_templates_name_len CHECK (char_length(name) >= 1 AND char_length(name) <= 200),
    CONSTRAINT chk_guardrail_templates_version  CHECK (version >= 1),
    CONSTRAINT chk_guardrail_templates_ref_count CHECK (reference_count >= 0)
);

COMMENT ON TABLE  guardrails.guardrail_templates                 IS 'Reusable guardrail template bundles (org-level + personal).';
COMMENT ON COLUMN guardrails.guardrail_templates.owner_id        IS 'FK: identity.users (app-layer).';
COMMENT ON COLUMN guardrails.guardrail_templates.reference_count IS 'Number of agents/systems currently using this template.';

CREATE INDEX idx_guardrail_templates_owner_id     ON guardrails.guardrail_templates (owner_id);
CREATE INDEX idx_guardrail_templates_owner_type   ON guardrails.guardrail_templates (owner_type);
CREATE INDEX idx_guardrail_templates_mandatory    ON guardrails.guardrail_templates (is_mandatory) WHERE is_mandatory = TRUE;
CREATE INDEX idx_guardrail_templates_created_at   ON guardrails.guardrail_templates (created_at);
CREATE INDEX idx_guardrail_templates_input_rules  ON guardrails.guardrail_templates USING GIN (input_rules);
CREATE INDEX idx_guardrail_templates_output_rules ON guardrails.guardrail_templates USING GIN (output_rules);
CREATE INDEX idx_guardrail_templates_behavioral   ON guardrails.guardrail_templates USING GIN (behavioral_rules);

CREATE TRIGGER trg_guardrail_templates_updated_at
    BEFORE UPDATE ON guardrails.guardrail_templates
    FOR EACH ROW EXECUTE FUNCTION guardrails.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: guardrail_violations
-- ---------------------------------------------------------------------------
CREATE TABLE guardrails.guardrail_violations (
    id                  UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    guardrail_id        UUID        NOT NULL,
    agent_id            UUID        NOT NULL,                     -- FK: agents.agents (app-layer)
    scope_type          guardrails.scope_type NOT NULL,
    violation_detail    JSONB       NOT NULL DEFAULT '{}'::jsonb,
    occurred_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_guardrail_violations_guardrail_id
        FOREIGN KEY (guardrail_id) REFERENCES guardrails.guardrail_configs (id) ON DELETE CASCADE
);

COMMENT ON TABLE  guardrails.guardrail_violations             IS 'Recorded guardrail violations from content checks and AgentCore policy decisions.';
COMMENT ON COLUMN guardrails.guardrail_violations.agent_id    IS 'FK: agents.agents (app-layer).';
COMMENT ON COLUMN guardrails.guardrail_violations.violation_detail IS 'Rule that fired, input/output snippet, severity, action taken.';

CREATE INDEX idx_guardrail_violations_guardrail_id ON guardrails.guardrail_violations (guardrail_id);
CREATE INDEX idx_guardrail_violations_agent_id     ON guardrails.guardrail_violations (agent_id);
CREATE INDEX idx_guardrail_violations_scope_type   ON guardrails.guardrail_violations (scope_type);
CREATE INDEX idx_guardrail_violations_occurred_at  ON guardrails.guardrail_violations (occurred_at);
CREATE INDEX idx_guardrail_violations_detail       ON guardrails.guardrail_violations USING GIN (violation_detail);

-- Composite: violations per agent, recent first (common dashboard query)
CREATE INDEX idx_guardrail_violations_agent_time ON guardrails.guardrail_violations (agent_id, occurred_at DESC);

COMMIT;
