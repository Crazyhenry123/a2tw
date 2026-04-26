-- =============================================================================
-- Agent2TheWorld Platform — MOBs Schema
-- Schema: mobs
-- Owner Service: MOB Orchestration Service
-- Tables: mobs, mob_members, mob_knowledge_bases, mob_memory_configs,
--         mob_sandbox_configs, mob_harnesses
-- =============================================================================

BEGIN;

-- ---------------------------------------------------------------------------
-- Schema
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS mobs;

-- ---------------------------------------------------------------------------
-- Trigger helper
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION mobs.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------------
-- ENUMs
-- ---------------------------------------------------------------------------
CREATE TYPE mobs.topology_type AS ENUM (
    'serial_pipeline',
    'parallel',
    'supervisor_executor',
    'custom'
);

CREATE TYPE mobs.mob_status AS ENUM (
    'draft',
    'ready',
    'active',
    'error'
);

CREATE TYPE mobs.network_policy AS ENUM (
    'deny_all',
    'allow_whitelisted',
    'allow_all'
);

CREATE TYPE mobs.kb_access_scope AS ENUM (
    'all_members',
    'specific_agents'
);

-- ---------------------------------------------------------------------------
-- Table: mobs
-- ---------------------------------------------------------------------------
CREATE TABLE mobs.mobs (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID        NOT NULL,                         -- FK: identity.users (app-layer)
    name            VARCHAR(200) NOT NULL,
    description     TEXT        NOT NULL DEFAULT '',
    target_task     TEXT        NOT NULL DEFAULT '',
    topology_type   mobs.topology_type NOT NULL DEFAULT 'serial_pipeline',
    topology_config JSONB       NOT NULL DEFAULT '{}'::jsonb,
    status          mobs.mob_status NOT NULL DEFAULT 'draft',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_mobs_name_len CHECK (char_length(name) >= 1 AND char_length(name) <= 200)
);

COMMENT ON TABLE  mobs.mobs                  IS 'Multi-agent Organization Blocks — collaborative agent teams.';
COMMENT ON COLUMN mobs.mobs.user_id          IS 'Owner. FK: identity.users (app-layer).';
COMMENT ON COLUMN mobs.mobs.target_task      IS 'High-level description of the task this MOB is designed to accomplish.';
COMMENT ON COLUMN mobs.mobs.topology_config  IS 'Custom topology graph definition when topology_type = custom.';

CREATE INDEX idx_mobs_user_id       ON mobs.mobs (user_id);
CREATE INDEX idx_mobs_status        ON mobs.mobs (status);
CREATE INDEX idx_mobs_topology_type ON mobs.mobs (topology_type);
CREATE INDEX idx_mobs_created_at    ON mobs.mobs (created_at);
CREATE INDEX idx_mobs_user_status   ON mobs.mobs (user_id, status);

CREATE TRIGGER trg_mobs_updated_at
    BEFORE UPDATE ON mobs.mobs
    FOR EACH ROW EXECUTE FUNCTION mobs.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: mob_members (many-to-many: mob <-> agent)
-- ---------------------------------------------------------------------------
CREATE TABLE mobs.mob_members (
    mob_id          UUID        NOT NULL,
    agent_id        UUID        NOT NULL,                         -- FK: agents.agents (app-layer)
    role_in_mob     VARCHAR(100),
    execution_order INTEGER,

    CONSTRAINT pk_mob_members PRIMARY KEY (mob_id, agent_id),
    CONSTRAINT fk_mob_members_mob_id
        FOREIGN KEY (mob_id) REFERENCES mobs.mobs (id) ON DELETE CASCADE,
    CONSTRAINT chk_mob_members_execution_order CHECK (execution_order IS NULL OR execution_order >= 0)
);

COMMENT ON TABLE  mobs.mob_members              IS 'Junction table: agents assigned to a MOB.';
COMMENT ON COLUMN mobs.mob_members.agent_id     IS 'FK: agents.agents (app-layer).';
COMMENT ON COLUMN mobs.mob_members.role_in_mob  IS 'e.g. "supervisor", "executor", "reviewer".';
COMMENT ON COLUMN mobs.mob_members.execution_order IS 'Defines ordering for serial_pipeline topology.';

CREATE INDEX idx_mob_members_agent_id ON mobs.mob_members (agent_id);
CREATE INDEX idx_mob_members_mob_id   ON mobs.mob_members (mob_id);

-- ---------------------------------------------------------------------------
-- Table: mob_knowledge_bases (many-to-many: mob <-> knowledge base)
-- ---------------------------------------------------------------------------
CREATE TABLE mobs.mob_knowledge_bases (
    mob_id              UUID        NOT NULL,
    knowledge_base_id   UUID        NOT NULL,                     -- FK: knowledge.knowledge_bases (app-layer)
    access_scope        mobs.kb_access_scope NOT NULL DEFAULT 'all_members',
    allowed_agent_ids   UUID[],

    CONSTRAINT pk_mob_knowledge_bases PRIMARY KEY (mob_id, knowledge_base_id),
    CONSTRAINT fk_mob_knowledge_bases_mob_id
        FOREIGN KEY (mob_id) REFERENCES mobs.mobs (id) ON DELETE CASCADE
);

COMMENT ON TABLE  mobs.mob_knowledge_bases                   IS 'Links MOBs to knowledge base resources.';
COMMENT ON COLUMN mobs.mob_knowledge_bases.knowledge_base_id IS 'FK: knowledge.knowledge_bases (app-layer).';
COMMENT ON COLUMN mobs.mob_knowledge_bases.allowed_agent_ids IS 'Restrict KB access to specific agents when access_scope = specific_agents.';

CREATE INDEX idx_mob_knowledge_bases_knowledge_base_id ON mobs.mob_knowledge_bases (knowledge_base_id);

-- ---------------------------------------------------------------------------
-- Table: mob_memory_configs (1:1 with mobs)
-- ---------------------------------------------------------------------------
CREATE TABLE mobs.mob_memory_configs (
    mob_id                      UUID        PRIMARY KEY,
    short_term_enabled          BOOLEAN     NOT NULL DEFAULT TRUE,
    long_term_enabled           BOOLEAN     NOT NULL DEFAULT FALSE,
    shared_blackboard_enabled   BOOLEAN     NOT NULL DEFAULT FALSE,
    max_capacity_tokens         BIGINT      NOT NULL DEFAULT 100000,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_mob_memory_configs_mob_id
        FOREIGN KEY (mob_id) REFERENCES mobs.mobs (id) ON DELETE CASCADE,
    CONSTRAINT chk_mob_memory_configs_capacity CHECK (max_capacity_tokens >= 0)
);

COMMENT ON TABLE mobs.mob_memory_configs IS 'Memory settings for a MOB: short-term, long-term, shared blackboard.';

CREATE TRIGGER trg_mob_memory_configs_updated_at
    BEFORE UPDATE ON mobs.mob_memory_configs
    FOR EACH ROW EXECUTE FUNCTION mobs.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: mob_sandbox_configs (1:1 with mobs)
-- ---------------------------------------------------------------------------
CREATE TABLE mobs.mob_sandbox_configs (
    mob_id              UUID        PRIMARY KEY,
    tool_whitelist      TEXT[]      NOT NULL DEFAULT '{}',
    cpu_limit           VARCHAR(20) NOT NULL DEFAULT '0.5',
    memory_limit_mb     INTEGER     NOT NULL DEFAULT 512,
    execution_timeout_ms INTEGER    NOT NULL DEFAULT 300000,
    network_policy      mobs.network_policy NOT NULL DEFAULT 'deny_all',
    allowed_domains     TEXT[],
    filesystem_paths    JSONB       NOT NULL DEFAULT '{"read":[],"write":[]}'::jsonb,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_mob_sandbox_configs_mob_id
        FOREIGN KEY (mob_id) REFERENCES mobs.mobs (id) ON DELETE CASCADE,
    CONSTRAINT chk_mob_sandbox_configs_memory    CHECK (memory_limit_mb > 0),
    CONSTRAINT chk_mob_sandbox_configs_timeout   CHECK (execution_timeout_ms > 0)
);

COMMENT ON TABLE  mobs.mob_sandbox_configs                IS 'Tool sandbox settings: resource limits, network & filesystem policies.';
COMMENT ON COLUMN mobs.mob_sandbox_configs.cpu_limit      IS 'Fractional vCPU string, e.g. "0.5".';
COMMENT ON COLUMN mobs.mob_sandbox_configs.filesystem_paths IS '{ "read": ["/path/..."], "write": ["/path/..."] }.';

CREATE TRIGGER trg_mob_sandbox_configs_updated_at
    BEFORE UPDATE ON mobs.mob_sandbox_configs
    FOR EACH ROW EXECUTE FUNCTION mobs.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: mob_harnesses (1:1 with mobs)
-- ---------------------------------------------------------------------------
CREATE TABLE mobs.mob_harnesses (
    mob_id                  UUID        PRIMARY KEY,
    output_validation_rules JSONB       NOT NULL DEFAULT '[]'::jsonb,
    retry_strategy          JSONB       NOT NULL DEFAULT '{}'::jsonb,
    human_review_trigger    JSONB       NOT NULL DEFAULT '{}'::jsonb,
    prohibited_actions      TEXT[]      NOT NULL DEFAULT '{}',
    max_consecutive_errors  INTEGER     NOT NULL DEFAULT 5,
    escalation_strategy     JSONB       NOT NULL DEFAULT '{}'::jsonb,
    communication_format    VARCHAR(50) NOT NULL DEFAULT 'json',
    deadlock_timeout_ms     INTEGER     NOT NULL DEFAULT 60000,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_mob_harnesses_mob_id
        FOREIGN KEY (mob_id) REFERENCES mobs.mobs (id) ON DELETE CASCADE,
    CONSTRAINT chk_mob_harnesses_max_errors    CHECK (max_consecutive_errors >= 1),
    CONSTRAINT chk_mob_harnesses_deadlock_timeout CHECK (deadlock_timeout_ms > 0)
);

COMMENT ON TABLE  mobs.mob_harnesses                       IS 'Team-level harness: error handling, escalation, behavioral boundaries.';
COMMENT ON COLUMN mobs.mob_harnesses.output_validation_rules IS 'JSONB array of validation rule objects.';
COMMENT ON COLUMN mobs.mob_harnesses.retry_strategy        IS '{ max_retries, backoff }.';
COMMENT ON COLUMN mobs.mob_harnesses.human_review_trigger  IS 'Conditions requiring human-in-the-loop review.';
COMMENT ON COLUMN mobs.mob_harnesses.escalation_strategy   IS '{ action: "pause_and_notify", ... }.';

CREATE INDEX idx_mob_harnesses_output_rules ON mobs.mob_harnesses USING GIN (output_validation_rules);

CREATE TRIGGER trg_mob_harnesses_updated_at
    BEFORE UPDATE ON mobs.mob_harnesses
    FOR EACH ROW EXECUTE FUNCTION mobs.set_updated_at();

COMMIT;
