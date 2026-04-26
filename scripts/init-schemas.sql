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
    suspended_by            UUID,
    suspended_at            TIMESTAMPTZ,
    suspension_expires_at   TIMESTAMPTZ,
    department_id           UUID,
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
CREATE INDEX idx_users_department_id ON identity.users (department_id);
CREATE INDEX idx_users_suspension_expires ON identity.users(suspension_expires_at) WHERE status = 'suspended' AND suspension_expires_at IS NOT NULL;

CREATE TRIGGER trg_users_updated_at
    BEFORE UPDATE ON identity.users
    FOR EACH ROW EXECUTE FUNCTION identity.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: departments
-- ---------------------------------------------------------------------------
CREATE TABLE identity.departments (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name        VARCHAR(200) NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_departments_name UNIQUE (name),
    CONSTRAINT chk_departments_name_len CHECK (char_length(name) >= 1 AND char_length(name) <= 200)
);

COMMENT ON TABLE identity.departments IS 'Department entities with referential integrity.';

CREATE TRIGGER trg_departments_updated_at
    BEFORE UPDATE ON identity.departments
    FOR EACH ROW EXECUTE FUNCTION identity.set_updated_at();

-- Add FK from users.department_id → departments (nullable for backward compat)
ALTER TABLE identity.users
    ADD CONSTRAINT fk_users_department_id
    FOREIGN KEY (department_id) REFERENCES identity.departments(id)
    ON DELETE RESTRICT;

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
-- =============================================================================
-- Agent2TheWorld Platform — Skills Schema
-- Schema: skills
-- Owner Service: Skill Registry Service
-- Tables: skills, skill_versions, skill_approvals
-- =============================================================================

BEGIN;

-- ---------------------------------------------------------------------------
-- Extension: pg_trgm (required for trigram-based full-text search indexes)
-- ---------------------------------------------------------------------------
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- ---------------------------------------------------------------------------
-- Schema
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS skills;

-- ---------------------------------------------------------------------------
-- Trigger helper
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION skills.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------------
-- ENUMs
-- ---------------------------------------------------------------------------
CREATE TYPE skills.skill_type AS ENUM (
    'tool_invocation',
    'knowledge_retrieval',
    'code_execution',
    'composite'
);

CREATE TYPE skills.skill_source AS ENUM (
    'system',
    'organization',
    'user'
);

CREATE TYPE skills.skill_security_level AS ENUM (
    'public',
    'internal',
    'confidential'
);

CREATE TYPE skills.skill_status AS ENUM (
    'draft',
    'pending_approval',
    'approved',
    'published',
    'delisted'
);

CREATE TYPE skills.approval_status AS ENUM (
    'pending',
    'approved',
    'rejected',
    'changes_requested'
);

-- ---------------------------------------------------------------------------
-- Table: skills
-- ---------------------------------------------------------------------------
CREATE TABLE skills.skills (
    id                      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name                    VARCHAR(200) NOT NULL,
    description             TEXT        NOT NULL DEFAULT '',
    category                VARCHAR(100) NOT NULL DEFAULT '',
    skill_type              skills.skill_type NOT NULL,
    source                  skills.skill_source NOT NULL DEFAULT 'user',
    owner_id                UUID        NOT NULL,                 -- FK: identity.users (app-layer)
    scope                   JSONB       NOT NULL DEFAULT '{}'::jsonb,
    security_level          skills.skill_security_level NOT NULL DEFAULT 'internal',
    status                  skills.skill_status NOT NULL DEFAULT 'draft',
    compatible_role_types   TEXT[]      NOT NULL DEFAULT '{}',
    current_version_id      UUID,                                 -- FK: skills.skill_versions (deferred below)
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_skills_name_len      CHECK (char_length(name) >= 1 AND char_length(name) <= 200),
    CONSTRAINT chk_skills_category_len  CHECK (char_length(category) <= 100)
);

COMMENT ON TABLE  skills.skills              IS 'Central skill registry: system-preset, org-distributed, and user-created.';
COMMENT ON COLUMN skills.skills.owner_id     IS 'Creator. FK: identity.users (app-layer).';
COMMENT ON COLUMN skills.skills.scope        IS '{ departments: [], role_types: [] } — who can see/use this skill.';
COMMENT ON COLUMN skills.skills.compatible_role_types IS 'Agent role types this skill is compatible with.';

CREATE INDEX idx_skills_owner_id          ON skills.skills (owner_id);
CREATE INDEX idx_skills_status            ON skills.skills (status);
CREATE INDEX idx_skills_source            ON skills.skills (source);
CREATE INDEX idx_skills_skill_type        ON skills.skills (skill_type);
CREATE INDEX idx_skills_category          ON skills.skills (category);
CREATE INDEX idx_skills_current_version   ON skills.skills (current_version_id);
CREATE INDEX idx_skills_created_at        ON skills.skills (created_at);
CREATE INDEX idx_skills_scope             ON skills.skills USING GIN (scope);

-- Full-text search support (pg_trgm)
CREATE INDEX idx_skills_name_trgm         ON skills.skills USING GIN (name gin_trgm_ops);
CREATE INDEX idx_skills_description_trgm  ON skills.skills USING GIN (description gin_trgm_ops);

CREATE TRIGGER trg_skills_updated_at
    BEFORE UPDATE ON skills.skills
    FOR EACH ROW EXECUTE FUNCTION skills.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: skill_versions
-- ---------------------------------------------------------------------------
CREATE TABLE skills.skill_versions (
    id                      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    skill_id                UUID        NOT NULL,
    version_number          INTEGER     NOT NULL,
    definition              JSONB       NOT NULL DEFAULT '{}'::jsonb,
    input_schema            JSONB       NOT NULL DEFAULT '{}'::jsonb,
    output_schema           JSONB       NOT NULL DEFAULT '{}'::jsonb,
    test_cases              JSONB       NOT NULL DEFAULT '[]'::jsonb,
    security_scan_result    JSONB,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_skill_versions_skill_id
        FOREIGN KEY (skill_id) REFERENCES skills.skills (id) ON DELETE CASCADE,
    CONSTRAINT uq_skill_versions_skill_version UNIQUE (skill_id, version_number),
    CONSTRAINT chk_skill_versions_version_number CHECK (version_number >= 1)
);

COMMENT ON TABLE  skills.skill_versions                    IS 'Immutable skill version snapshots.';
COMMENT ON COLUMN skills.skill_versions.definition         IS '{ api_config?, code_artifact_s3_key?, prompt_template? }.';
COMMENT ON COLUMN skills.skill_versions.security_scan_result IS 'Per-stage pass/fail from SAST, dependency scan, sandbox exec, behavioral analysis.';

CREATE INDEX idx_skill_versions_skill_id      ON skills.skill_versions (skill_id);
CREATE INDEX idx_skill_versions_created_at    ON skills.skill_versions (created_at);

-- Now add the deferred FK from skills.current_version_id → skill_versions
ALTER TABLE skills.skills
    ADD CONSTRAINT fk_skills_current_version_id
    FOREIGN KEY (current_version_id) REFERENCES skills.skill_versions (id)
    ON DELETE SET NULL;

-- ---------------------------------------------------------------------------
-- Table: skill_approvals
-- ---------------------------------------------------------------------------
CREATE TABLE skills.skill_approvals (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    skill_id        UUID        NOT NULL,
    version_id      UUID        NOT NULL,
    submitted_by    UUID        NOT NULL,                         -- FK: identity.users (app-layer)
    reviewer_id     UUID,                                         -- FK: identity.users (app-layer)
    status          skills.approval_status NOT NULL DEFAULT 'pending',
    review_comment  TEXT,
    submitted_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    reviewed_at     TIMESTAMPTZ,
    approval_scope          VARCHAR(20) NOT NULL DEFAULT 'platform',
    approved_for_department VARCHAR(200),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_skill_approvals_skill_id
        FOREIGN KEY (skill_id) REFERENCES skills.skills (id) ON DELETE CASCADE,
    CONSTRAINT fk_skill_approvals_version_id
        FOREIGN KEY (version_id) REFERENCES skills.skill_versions (id) ON DELETE CASCADE,
    CONSTRAINT chk_approval_scope CHECK (approval_scope IN ('department', 'platform'))
);

COMMENT ON TABLE  skills.skill_approvals               IS 'Approval workflow records for user-submitted skills.';
COMMENT ON COLUMN skills.skill_approvals.submitted_by  IS 'FK: identity.users (app-layer).';
COMMENT ON COLUMN skills.skill_approvals.reviewer_id   IS 'FK: identity.users (app-layer). NULL until a reviewer picks it up.';

CREATE INDEX idx_skill_approvals_skill_id     ON skills.skill_approvals (skill_id);
CREATE INDEX idx_skill_approvals_version_id   ON skills.skill_approvals (version_id);
CREATE INDEX idx_skill_approvals_submitted_by ON skills.skill_approvals (submitted_by);
CREATE INDEX idx_skill_approvals_reviewer_id  ON skills.skill_approvals (reviewer_id);
CREATE INDEX idx_skill_approvals_status       ON skills.skill_approvals (status);

-- Partial index for the approval queue: only pending items
CREATE INDEX idx_skill_approvals_pending
    ON skills.skill_approvals (submitted_at)
    WHERE status = 'pending';

CREATE TRIGGER trg_skill_approvals_updated_at
    BEFORE UPDATE ON skills.skill_approvals
    FOR EACH ROW EXECUTE FUNCTION skills.set_updated_at();

COMMIT;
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

-- ---------------------------------------------------------------------------
-- Table: mob_mcp_servers (many-to-many: MOB <-> MCP server from catalog)
-- ---------------------------------------------------------------------------
CREATE TABLE mobs.mob_mcp_servers (
    mob_id          UUID NOT NULL,
    catalog_id      UUID NOT NULL,
    resource_name   VARCHAR(256) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_mob_mcp_servers PRIMARY KEY (mob_id, catalog_id),
    CONSTRAINT fk_mob_mcp_mob_id FOREIGN KEY (mob_id)
        REFERENCES mobs.mobs (id) ON DELETE CASCADE
);

COMMENT ON TABLE mobs.mob_mcp_servers IS 'Links MOBs to MCP server resources from the authorized catalog.';

CREATE INDEX idx_mob_mcp_catalog_id ON mobs.mob_mcp_servers (catalog_id);

COMMIT;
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
    resource_name   VARCHAR(256)    NOT NULL,
    resource_type   VARCHAR(100)    NOT NULL,
    added_at        TIMESTAMPTZ     NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_workspace_credentials PRIMARY KEY (workspace_id, resource_name),
    CONSTRAINT fk_workspace_credentials_workspace_id
        FOREIGN KEY (workspace_id) REFERENCES workspaces.workspaces (id) ON DELETE CASCADE
);

COMMENT ON TABLE  workspaces.workspace_credentials              IS 'Junction table: AWS resources/credentials assigned to a workspace.';
COMMENT ON COLUMN workspaces.workspace_credentials.resource_name IS 'Resource identifier matching credential service resource name.';

CREATE INDEX idx_workspace_credentials_workspace_id ON workspaces.workspace_credentials (workspace_id);

-- ---------------------------------------------------------------------------
-- Table: workspace_knowledge_bases (many-to-many: workspace <-> knowledge base)
-- ---------------------------------------------------------------------------
CREATE TABLE workspaces.workspace_knowledge_bases (
    workspace_id        UUID NOT NULL,
    knowledge_base_id   UUID NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_workspace_knowledge_bases PRIMARY KEY (workspace_id, knowledge_base_id),
    CONSTRAINT fk_wkb_workspace_id FOREIGN KEY (workspace_id)
        REFERENCES workspaces.workspaces (id) ON DELETE CASCADE
);

COMMENT ON TABLE workspaces.workspace_knowledge_bases IS 'Links workspaces to knowledge base resources for RAG retrieval.';

CREATE INDEX idx_wkb_knowledge_base_id ON workspaces.workspace_knowledge_bases (knowledge_base_id);

COMMIT;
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
    'proposal_ready',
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
-- =============================================================================
-- Agent2TheWorld Platform — Governance Schema
-- Schema: governance
-- Owner Service: Admin & Governance Service
-- Tables: iam_policy_templates, scan_results, scan_findings,
--         permission_requests, compliance_scores
-- =============================================================================

BEGIN;

-- ---------------------------------------------------------------------------
-- Schema
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS governance;

-- ---------------------------------------------------------------------------
-- Trigger helper
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION governance.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------------
-- ENUMs
-- ---------------------------------------------------------------------------
CREATE TYPE governance.finding_severity AS ENUM (
    'high',
    'medium',
    'low',
    'compliant'
);

CREATE TYPE governance.alert_status AS ENUM (
    'open',
    'acknowledged',
    'resolved',
    'dismissed'
);

CREATE TYPE governance.permission_request_status AS ENUM (
    'pending',
    'approved',
    'rejected'
);

CREATE TYPE governance.compliance_label AS ENUM (
    'excellent',
    'good',
    'needs_improvement',
    'high_risk'
);

-- ---------------------------------------------------------------------------
-- Table: iam_policy_templates
-- ---------------------------------------------------------------------------
CREATE TABLE governance.iam_policy_templates (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name            VARCHAR(200) NOT NULL,
    description     TEXT        NOT NULL DEFAULT '',
    policy_document JSONB       NOT NULL,
    is_system       BOOLEAN     NOT NULL DEFAULT FALSE,
    created_by      UUID        NOT NULL,                         -- FK: identity.users (app-layer)
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_iam_policy_templates_name     UNIQUE (name),
    CONSTRAINT chk_iam_policy_templates_name_len CHECK (char_length(name) >= 1 AND char_length(name) <= 200)
);

COMMENT ON TABLE  governance.iam_policy_templates                IS 'Reusable AWS IAM policy templates managed by admins.';
COMMENT ON COLUMN governance.iam_policy_templates.policy_document IS 'Full IAM policy JSON document.';
COMMENT ON COLUMN governance.iam_policy_templates.created_by     IS 'FK: identity.users (app-layer).';
COMMENT ON COLUMN governance.iam_policy_templates.is_system      IS 'TRUE for platform-provided templates that cannot be deleted.';

CREATE INDEX idx_iam_policy_templates_created_by  ON governance.iam_policy_templates (created_by);
CREATE INDEX idx_iam_policy_templates_created_at  ON governance.iam_policy_templates (created_at);
CREATE INDEX idx_iam_policy_templates_policy_doc  ON governance.iam_policy_templates USING GIN (policy_document);

CREATE TRIGGER trg_iam_policy_templates_updated_at
    BEFORE UPDATE ON governance.iam_policy_templates
    FOR EACH ROW EXECUTE FUNCTION governance.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: scan_results
-- ---------------------------------------------------------------------------
CREATE TABLE governance.scan_results (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    triggered_by    VARCHAR(50) NOT NULL DEFAULT 'scheduled',
    started_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at    TIMESTAMPTZ,
    total_users     INTEGER     NOT NULL DEFAULT 0,
    total_findings  INTEGER     NOT NULL DEFAULT 0,
    high_count      INTEGER     NOT NULL DEFAULT 0,
    medium_count    INTEGER     NOT NULL DEFAULT 0,
    low_count       INTEGER     NOT NULL DEFAULT 0,
    summary         JSONB       NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_scan_results_triggered_by CHECK (triggered_by IN ('scheduled', 'manual')),
    CONSTRAINT chk_scan_results_counts       CHECK (high_count >= 0 AND medium_count >= 0 AND low_count >= 0)
);

COMMENT ON TABLE  governance.scan_results             IS 'Security scan execution records (daily scheduled + ad-hoc).';
COMMENT ON COLUMN governance.scan_results.triggered_by IS '"scheduled" (daily cron) or "manual" (admin-initiated).';

CREATE INDEX idx_scan_results_started_at ON governance.scan_results (started_at);
CREATE INDEX idx_scan_results_created_at ON governance.scan_results (created_at);

CREATE TRIGGER trg_scan_results_updated_at
    BEFORE UPDATE ON governance.scan_results
    FOR EACH ROW EXECUTE FUNCTION governance.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: scan_findings
-- ---------------------------------------------------------------------------
CREATE TABLE governance.scan_findings (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    scan_id         UUID        NOT NULL,
    user_id         UUID        NOT NULL,                         -- FK: identity.users (app-layer)
    resource_type   VARCHAR(100) NOT NULL,
    resource_id     UUID        NOT NULL,
    rule_name       VARCHAR(200) NOT NULL,
    severity        governance.finding_severity NOT NULL,
    description     TEXT        NOT NULL DEFAULT '',
    detail          JSONB       NOT NULL DEFAULT '{}'::jsonb,
    alert_status    governance.alert_status NOT NULL DEFAULT 'open',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_scan_findings_scan_id
        FOREIGN KEY (scan_id) REFERENCES governance.scan_results (id) ON DELETE CASCADE,
    CONSTRAINT chk_scan_findings_resource_type_len CHECK (char_length(resource_type) >= 1 AND char_length(resource_type) <= 100),
    CONSTRAINT chk_scan_findings_rule_name_len     CHECK (char_length(rule_name) >= 1 AND char_length(rule_name) <= 200)
);

COMMENT ON TABLE  governance.scan_findings              IS 'Individual findings from a security scan.';
COMMENT ON COLUMN governance.scan_findings.user_id      IS 'FK: identity.users (app-layer). The user whose resource had the finding.';
COMMENT ON COLUMN governance.scan_findings.resource_type IS 'e.g. "agent_harness", "mob_sandbox", "guardrail_config".';
COMMENT ON COLUMN governance.scan_findings.resource_id   IS 'UUID of the resource that was scanned.';

CREATE INDEX idx_scan_findings_scan_id       ON governance.scan_findings (scan_id);
CREATE INDEX idx_scan_findings_user_id       ON governance.scan_findings (user_id);
CREATE INDEX idx_scan_findings_severity      ON governance.scan_findings (severity);
CREATE INDEX idx_scan_findings_alert_status  ON governance.scan_findings (alert_status);
CREATE INDEX idx_scan_findings_resource      ON governance.scan_findings (resource_type, resource_id);
CREATE INDEX idx_scan_findings_created_at    ON governance.scan_findings (created_at);
CREATE INDEX idx_scan_findings_detail        ON governance.scan_findings USING GIN (detail);

-- Partial index: open high-severity findings for the security dashboard
CREATE INDEX idx_scan_findings_open_high
    ON governance.scan_findings (created_at DESC)
    WHERE severity = 'high' AND alert_status = 'open';

CREATE TRIGGER trg_scan_findings_updated_at
    BEFORE UPDATE ON governance.scan_findings
    FOR EACH ROW EXECUTE FUNCTION governance.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: permission_requests
-- ---------------------------------------------------------------------------
CREATE TABLE governance.permission_requests (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID        NOT NULL,                         -- FK: identity.users (app-layer)
    current_policy  JSONB       NOT NULL DEFAULT '{}'::jsonb,
    requested_policy JSONB      NOT NULL DEFAULT '{}'::jsonb,
    justification   TEXT        NOT NULL DEFAULT '',
    status          governance.permission_request_status NOT NULL DEFAULT 'pending',
    reviewer_id     UUID,                                         -- FK: identity.users (app-layer)
    review_comment  TEXT,
    reviewed_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE  governance.permission_requests               IS 'User-submitted requests for expanded AWS permissions.';
COMMENT ON COLUMN governance.permission_requests.user_id       IS 'FK: identity.users (app-layer). The requesting user.';
COMMENT ON COLUMN governance.permission_requests.reviewer_id   IS 'FK: identity.users (app-layer). Admin who reviewed.';
COMMENT ON COLUMN governance.permission_requests.current_policy IS 'Snapshot of the user''s IAM policy at time of request.';
COMMENT ON COLUMN governance.permission_requests.requested_policy IS 'Desired expanded IAM policy.';

CREATE INDEX idx_permission_requests_user_id     ON governance.permission_requests (user_id);
CREATE INDEX idx_permission_requests_status      ON governance.permission_requests (status);
CREATE INDEX idx_permission_requests_reviewer_id ON governance.permission_requests (reviewer_id);
CREATE INDEX idx_permission_requests_created_at  ON governance.permission_requests (created_at);

-- Partial index: pending approval queue
CREATE INDEX idx_permission_requests_pending
    ON governance.permission_requests (created_at)
    WHERE status = 'pending';

CREATE TRIGGER trg_permission_requests_updated_at
    BEFORE UPDATE ON governance.permission_requests
    FOR EACH ROW EXECUTE FUNCTION governance.set_updated_at();

-- ---------------------------------------------------------------------------
-- Table: compliance_scores
-- ---------------------------------------------------------------------------
CREATE TABLE governance.compliance_scores (
    id                          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id                     UUID        NOT NULL,             -- FK: identity.users (app-layer)
    scan_id                     UUID        NOT NULL,
    overall_score               REAL        NOT NULL,
    harness_completeness        REAL        NOT NULL DEFAULT 0.0,
    guardrail_enablement        REAL        NOT NULL DEFAULT 0.0,
    credential_compliance       REAL        NOT NULL DEFAULT 0.0,
    incident_score              REAL        NOT NULL DEFAULT 0.0,
    remediation_timeliness      REAL        NOT NULL DEFAULT 0.0,
    label                       governance.compliance_label NOT NULL DEFAULT 'needs_improvement',
    computed_at                 TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_compliance_scores_scan_id
        FOREIGN KEY (scan_id) REFERENCES governance.scan_results (id) ON DELETE CASCADE,
    CONSTRAINT uq_compliance_scores_user_scan UNIQUE (user_id, scan_id),
    CONSTRAINT chk_compliance_scores_overall    CHECK (overall_score >= 0.0 AND overall_score <= 100.0),
    CONSTRAINT chk_compliance_scores_harness    CHECK (harness_completeness >= 0.0 AND harness_completeness <= 1.0),
    CONSTRAINT chk_compliance_scores_guardrail  CHECK (guardrail_enablement >= 0.0 AND guardrail_enablement <= 1.0),
    CONSTRAINT chk_compliance_scores_credential CHECK (credential_compliance >= 0.0 AND credential_compliance <= 1.0),
    CONSTRAINT chk_compliance_scores_incident   CHECK (incident_score >= 0.0 AND incident_score <= 1.0),
    CONSTRAINT chk_compliance_scores_remediation CHECK (remediation_timeliness >= 0.0 AND remediation_timeliness <= 1.0)
);

COMMENT ON TABLE  governance.compliance_scores                     IS 'Weighted compliance scores computed per-user per-scan.';
COMMENT ON COLUMN governance.compliance_scores.user_id             IS 'FK: identity.users (app-layer).';
COMMENT ON COLUMN governance.compliance_scores.overall_score       IS 'Weighted composite score 0-100.';
COMMENT ON COLUMN governance.compliance_scores.harness_completeness IS 'Dimension score 0.0-1.0 (weight 0.25).';
COMMENT ON COLUMN governance.compliance_scores.guardrail_enablement IS 'Dimension score 0.0-1.0 (weight 0.25).';
COMMENT ON COLUMN governance.compliance_scores.credential_compliance IS 'Dimension score 0.0-1.0 (weight 0.20).';
COMMENT ON COLUMN governance.compliance_scores.incident_score       IS 'Dimension score 0.0-1.0 (weight 0.15).';
COMMENT ON COLUMN governance.compliance_scores.remediation_timeliness IS 'Dimension score 0.0-1.0 (weight 0.15).';
COMMENT ON COLUMN governance.compliance_scores.label               IS 'Human-readable label: excellent (>90), good (70-90), needs_improvement (50-70), high_risk (<50).';

CREATE INDEX idx_compliance_scores_user_id     ON governance.compliance_scores (user_id);
CREATE INDEX idx_compliance_scores_scan_id     ON governance.compliance_scores (scan_id);
CREATE INDEX idx_compliance_scores_label       ON governance.compliance_scores (label);
CREATE INDEX idx_compliance_scores_computed_at ON governance.compliance_scores (computed_at);

-- Composite: latest score per user (common dashboard query)
CREATE INDEX idx_compliance_scores_user_latest ON governance.compliance_scores (user_id, computed_at DESC);

-- Partial index: users at risk
CREATE INDEX idx_compliance_scores_high_risk
    ON governance.compliance_scores (user_id)
    WHERE label = 'high_risk';

CREATE TRIGGER trg_compliance_scores_updated_at
    BEFORE UPDATE ON governance.compliance_scores
    FOR EACH ROW EXECUTE FUNCTION governance.set_updated_at();

COMMIT;
-- =============================================================================
-- Agent2TheWorld Platform — Knowledge Base Schema
-- Schema: knowledge
-- Owner Service: Knowledge Base Service
-- Tables: knowledge_bases
-- =============================================================================

BEGIN;

-- ---------------------------------------------------------------------------
-- Schema
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS knowledge;

-- ---------------------------------------------------------------------------
-- Trigger helper
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION knowledge.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------------
-- ENUMs
-- ---------------------------------------------------------------------------
CREATE TYPE knowledge.knowledge_base_status AS ENUM (
    'draft',
    'indexing',
    'ready',
    'error',
    'published'
);

CREATE TYPE knowledge.kb_owner_type AS ENUM (
    'user',
    'organization'
);

CREATE TYPE knowledge.kb_source_type AS ENUM (
    's3_path',
    'manual_upload',
    'bedrock_kb',
    'kendra'
);

-- Vector store backends for Bedrock KB + Kendra retriever.
-- Must stay in sync with scripts/migrations/020_dept_admin_workstation.sql.
CREATE TYPE knowledge.kb_vector_store_type AS ENUM (
    's3_vectors',
    'opensearch_serverless',
    'aurora_pgvector',
    'kendra'
);

-- ---------------------------------------------------------------------------
-- Table: knowledge_bases
-- ---------------------------------------------------------------------------
CREATE TABLE knowledge.knowledge_bases (
    id                  UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id            UUID        NOT NULL,                            -- FK: identity.users (app-layer)
    owner_type          knowledge.kb_owner_type NOT NULL,
    name                VARCHAR(255) NOT NULL,
    description         TEXT        NOT NULL DEFAULT '',
    category            VARCHAR(100) NOT NULL DEFAULT '',
    source_type         knowledge.kb_source_type NOT NULL,
    source_config       JSONB       NOT NULL DEFAULT '{}'::jsonb,
    scope               JSONB,                                           -- For org KBs: { departments, roles }
    status              knowledge.knowledge_base_status NOT NULL DEFAULT 'draft',
    document_count      INTEGER     NOT NULL DEFAULT 0,
    bedrock_kb_id       VARCHAR(255),
    -- Bedrock KB build fields (Phase 2 of dept-admin workstation).
    vector_store_type   knowledge.kb_vector_store_type,
    vector_store_config JSONB       NOT NULL DEFAULT '{}'::jsonb,
    bedrock_kb_arn      TEXT,
    embedding_model_arn TEXT,
    kendra_index_id     VARCHAR(128),
    -- FK added below after governance.department_knowledge_bases is defined.
    dept_kb_id          UUID,
    last_indexed_at     TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_knowledge_bases_name_len     CHECK (char_length(name) >= 1 AND char_length(name) <= 255),
    CONSTRAINT chk_knowledge_bases_category_len CHECK (char_length(category) <= 100),
    CONSTRAINT chk_knowledge_bases_doc_count    CHECK (document_count >= 0)
);

COMMENT ON TABLE  knowledge.knowledge_bases              IS 'Knowledge base definitions for RAG retrieval.';
COMMENT ON COLUMN knowledge.knowledge_bases.owner_id     IS 'FK: identity.users (app-layer). Owner of the knowledge base.';
COMMENT ON COLUMN knowledge.knowledge_bases.source_config IS 'Source-specific config, e.g. { s3_bucket, s3_prefix } or { bedrock_kb_id }.';
COMMENT ON COLUMN knowledge.knowledge_bases.scope        IS 'For org-level KBs: { departments, roles } access scope.';
COMMENT ON COLUMN knowledge.knowledge_bases.bedrock_kb_id IS 'Amazon Bedrock Knowledge Base resource ID.';
COMMENT ON COLUMN knowledge.knowledge_bases.dept_kb_id   IS 'FK: governance.department_knowledge_bases. Set below.';

CREATE INDEX idx_knowledge_bases_owner_id     ON knowledge.knowledge_bases (owner_id);
CREATE INDEX idx_knowledge_bases_status       ON knowledge.knowledge_bases (status);
CREATE INDEX idx_knowledge_bases_category     ON knowledge.knowledge_bases (category);
CREATE INDEX idx_knowledge_bases_owner_status ON knowledge.knowledge_bases (owner_type, status);
CREATE INDEX idx_knowledge_bases_scope        ON knowledge.knowledge_bases USING GIN (scope);

CREATE TRIGGER trg_knowledge_bases_updated_at
    BEFORE UPDATE ON knowledge.knowledge_bases
    FOR EACH ROW EXECUTE FUNCTION knowledge.set_updated_at();

COMMIT;
-- =============================================================================
-- Agent2TheWorld Platform — Credentials Schema
-- Schema: credentials
-- Owner Service: Credential Service
-- Tables: credential_profiles
-- =============================================================================

BEGIN;

CREATE SCHEMA IF NOT EXISTS credentials;

-- ---------------------------------------------------------------------------
-- Table: credential_profiles (persisted AWS credential profiles)
-- ---------------------------------------------------------------------------
CREATE TABLE credentials.credential_profiles (
    id                  UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id             UUID        NOT NULL,
    name                VARCHAR(200) NOT NULL,
    provider            VARCHAR(50) NOT NULL DEFAULT 'aws',
    masked_key          VARCHAR(50) NOT NULL DEFAULT '****',
    region              VARCHAR(50) NOT NULL DEFAULT 'us-east-1',
    encrypted_payload   TEXT        NOT NULL,
    status              VARCHAR(20) NOT NULL DEFAULT 'valid',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_credential_user_name UNIQUE (user_id, name)
);

COMMENT ON TABLE credentials.credential_profiles IS 'Persisted AWS credential profiles (encrypted payloads).';

CREATE INDEX idx_credential_profiles_user_id ON credentials.credential_profiles (user_id);

COMMIT;

-- =============================================================================
-- Seed Data: System Roles, Default Quota Template, Admin User
-- =============================================================================
BEGIN;

-- Default quota template
INSERT INTO identity.quota_templates (id, name, max_workspaces, max_mobs_per_workspace, max_agents, max_deployed_systems, monthly_token_limit, storage_limit_bytes)
VALUES ('00000000-0000-0000-0000-000000000001', 'standard', 5, 10, 50, 5, 10000000, 10737418240)
ON CONFLICT (name) DO NOTHING;

-- System roles
INSERT INTO identity.roles (id, name, level, permissions, quota_template_id, is_system) VALUES
    ('00000000-0000-0000-0000-000000000010', 'superadmin', 0, '["*:*"]'::jsonb, '00000000-0000-0000-0000-000000000001', true),
    ('00000000-0000-0000-0000-000000000011', 'dept_admin', 1, '["agents:*","skills:*","mobs:*","workspaces:*","credentials:manage","resources:scan","generator:create","deployments:manage","guardrails:manage","admin:users:manage"]'::jsonb, '00000000-0000-0000-0000-000000000001', true),
    ('00000000-0000-0000-0000-000000000012', 'user', 2, '["agents:create","agents:read","agents:update","agents:delete","skills:read","skills:create","mobs:create","mobs:read","mobs:update","mobs:delete","workspaces:create","workspaces:read","workspaces:update","workspaces:delete","credentials:manage","resources:scan","generator:create","deployments:manage","guardrails:manage"]'::jsonb, '00000000-0000-0000-0000-000000000001', true),
    ('00000000-0000-0000-0000-000000000013', 'readonly', 3, '["agents:read","skills:read","mobs:read","workspaces:read"]'::jsonb, '00000000-0000-0000-0000-000000000001', true)
ON CONFLICT (name) DO NOTHING;

-- ---------------------------------------------------------------------------
-- Table: agent_memories (persistent memory for Expert Agent per user)
-- ---------------------------------------------------------------------------
CREATE TABLE generator.agent_memories (
    id                UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id           UUID        NOT NULL,
    workspace_id      UUID,                    -- NULL = global user memory
    category          VARCHAR(50) NOT NULL,
    content           TEXT        NOT NULL,
    relevance_score   REAL        NOT NULL DEFAULT 1.0,
    token_count       INTEGER     NOT NULL DEFAULT 0,
    source_session_id UUID,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_accessed_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at        TIMESTAMPTZ,

    CONSTRAINT chk_memory_category CHECK (category IN (
        'session_summary', 'design_decision', 'preference',
        'fact', 'pattern', 'resource_note', 'iteration_note'
    )),
    CONSTRAINT chk_memory_relevance CHECK (relevance_score >= 0 AND relevance_score <= 1)
);

COMMENT ON TABLE generator.agent_memories IS 'Persistent memory store for the Expert Agent — per user, scoped to workspace or global.';

CREATE INDEX idx_memories_user_workspace ON generator.agent_memories(user_id, workspace_id);
CREATE INDEX idx_memories_user_global ON generator.agent_memories(user_id) WHERE workspace_id IS NULL;
CREATE INDEX idx_memories_relevance ON generator.agent_memories(relevance_score DESC);
CREATE INDEX idx_memories_expires ON generator.agent_memories(expires_at) WHERE expires_at IS NOT NULL;

-- (No updated_at trigger — the table has last_accessed_at which is explicitly
-- updated by MemoryManager; set_updated_at() would reference NEW.updated_at
-- which doesn't exist and would abort every UPDATE — see migration 018.)

-- ---------------------------------------------------------------------------
-- Table: memory_quotas (department-level memory storage limits set by admin)
-- ---------------------------------------------------------------------------
CREATE TABLE generator.memory_quotas (
    department                    VARCHAR(200)  PRIMARY KEY,
    global_memory_limit_bytes     BIGINT        NOT NULL DEFAULT 104857600,   -- 100 MB
    workspace_memory_limit_bytes  BIGINT        NOT NULL DEFAULT 10485760,    -- 10 MB
    created_at                    TIMESTAMPTZ   NOT NULL DEFAULT NOW(),
    updated_at                    TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE generator.memory_quotas IS 'Admin-configurable memory storage limits per department.';

CREATE TRIGGER trg_memory_quotas_updated_at
    BEFORE UPDATE ON generator.memory_quotas
    FOR EACH ROW EXECUTE FUNCTION generator.set_updated_at();

-- ---------------------------------------------------------------------------
-- Governance: Department throttles (set by global admin)
-- ---------------------------------------------------------------------------
CREATE TABLE governance.department_throttles (
    department              VARCHAR(200) PRIMARY KEY,
    max_agents              INTEGER     NOT NULL DEFAULT 100,
    max_mobs                INTEGER     NOT NULL DEFAULT 50,
    max_workspaces          INTEGER     NOT NULL DEFAULT 20,
    max_deployed_systems    INTEGER     NOT NULL DEFAULT 10,
    monthly_token_limit     BIGINT      NOT NULL DEFAULT 50000000,
    max_knowledge_bases     INTEGER     NOT NULL DEFAULT 10,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE governance.department_throttles IS 'Per-department resource limits set by global admin.';

CREATE TRIGGER trg_dept_throttles_updated_at
    BEFORE UPDATE ON governance.department_throttles
    FOR EACH ROW EXECUTE FUNCTION governance.set_updated_at();

-- ---------------------------------------------------------------------------
-- Governance: Global resource catalog (authorized by global admin)
-- ---------------------------------------------------------------------------
CREATE TABLE governance.authorized_resources (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    resource_type   VARCHAR(50) NOT NULL,
    resource_id     VARCHAR(256) NOT NULL,
    resource_name   VARCHAR(256) NOT NULL,
    description     TEXT,
    category        VARCHAR(100),
    authorized_by   UUID        NOT NULL,
    status          VARCHAR(20) NOT NULL DEFAULT 'active',
    source_metadata JSONB       NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_auth_resource_type CHECK (resource_type IN ('skill', 'mcp_server', 'tool', 'model', 'knowledge_base')),
    CONSTRAINT chk_auth_status CHECK (status IN ('active', 'suspended')),
    CONSTRAINT uq_auth_resource UNIQUE (resource_type, resource_id)
);

CREATE INDEX IF NOT EXISTS idx_authorized_resources_source_metadata
    ON governance.authorized_resources USING GIN (source_metadata);

COMMENT ON TABLE governance.authorized_resources IS 'Platform-wide catalog of authorized skills, MCPs, tools, and models.';

-- ---------------------------------------------------------------------------
-- Governance: Department resource selections (from global catalog)
-- ---------------------------------------------------------------------------
CREATE TABLE governance.department_resource_selections (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    department      VARCHAR(200) NOT NULL,
    resource_type   VARCHAR(50) NOT NULL,
    resource_id     VARCHAR(256) NOT NULL,
    selected_by     UUID        NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_dept_resource UNIQUE (department, resource_type, resource_id)
);

COMMENT ON TABLE governance.department_resource_selections IS 'Resources enabled per department by dept admin, selected from global catalog.';

-- ---------------------------------------------------------------------------
-- Governance: Department knowledge bases (authored by dept admin)
-- ---------------------------------------------------------------------------
CREATE TABLE governance.department_knowledge_bases (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    department      VARCHAR(200) NOT NULL,
    name            VARCHAR(256) NOT NULL,
    description     TEXT,
    source_type     VARCHAR(50) NOT NULL,
    source_config   JSONB       NOT NULL DEFAULT '{}',
    status          VARCHAR(20) NOT NULL DEFAULT 'draft',
    created_by      UUID        NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_kb_source CHECK (source_type IN ('s3', 'manual', 'bedrock_kb', 'url')),
    CONSTRAINT chk_kb_status CHECK (status IN ('draft', 'published', 'archived'))
);

COMMENT ON TABLE governance.department_knowledge_bases IS 'Knowledge bases authored by dept admins, accessible to department members.';

CREATE INDEX idx_dept_kb_department ON governance.department_knowledge_bases(department);
-- Composite for filter-by-status lists (e.g. dept admin UI pagination).
CREATE INDEX idx_dept_kb_department_status ON governance.department_knowledge_bases(department, status);

CREATE TRIGGER trg_dept_kb_updated_at
    BEFORE UPDATE ON governance.department_knowledge_bases
    FOR EACH ROW EXECUTE FUNCTION governance.set_updated_at();

-- Backfill the FK from knowledge.knowledge_bases defined earlier. Must happen
-- after governance.department_knowledge_bases exists.
ALTER TABLE knowledge.knowledge_bases
    ADD CONSTRAINT fk_kb_dept_kb
        FOREIGN KEY (dept_kb_id)
        REFERENCES governance.department_knowledge_bases (id)
        ON DELETE SET NULL;

-- =============================================================================
-- Deployments Schema
-- Owner Service: Deployment Service
-- =============================================================================
CREATE SCHEMA IF NOT EXISTS deployments;

CREATE TABLE deployments.deployments (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    proposal_id         UUID NOT NULL,
    workspace_id        UUID NOT NULL,
    user_id             UUID NOT NULL,
    status              VARCHAR(20) NOT NULL DEFAULT 'building',
    current_step        VARCHAR(50),
    checkpoint_step     VARCHAR(64),       -- last successful step; see migration 019
    retry_count         INTEGER NOT NULL DEFAULT 0,
    error               TEXT,
    agentcore_resources JSONB DEFAULT '{}',
    started_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at        TIMESTAMPTZ
);
CREATE INDEX idx_deployments_workspace ON deployments.deployments(workspace_id);
CREATE INDEX idx_deployments_user ON deployments.deployments(user_id);
CREATE INDEX idx_deployments_status ON deployments.deployments(status);

-- Append-only per-substep timeline consumed by the SSE stream endpoint
-- and the frontend DeploymentDetailPage timeline (see migration 019).
CREATE TABLE deployments.deployment_events (
    id             UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    deployment_id  UUID NOT NULL REFERENCES deployments.deployments(id) ON DELETE CASCADE,
    step           VARCHAR(64) NOT NULL,
    substep        VARCHAR(128),
    level          VARCHAR(16) NOT NULL DEFAULT 'info',  -- info | warn | error | success
    message        TEXT NOT NULL,
    detail         JSONB,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sequence_num   BIGSERIAL
);
CREATE INDEX idx_events_deployment
    ON deployments.deployment_events(deployment_id, sequence_num);

-- ---------------------------------------------------------------------------
-- Table: deployment_packages (migrations 016 + 017)
--   Versioned, reviewable deployment artifacts built from confirmed
--   ProposalV2s. Signing freezes the content hash for repeatable deploy.
-- ---------------------------------------------------------------------------
CREATE TABLE deployments.deployment_packages (
    pkg_id          UUID         PRIMARY KEY,
    workspace_id    UUID         NOT NULL REFERENCES workspaces.workspaces(id) ON DELETE CASCADE,
    proposal_id     UUID         NOT NULL REFERENCES generator.system_proposals(id) ON DELETE RESTRICT,
    s3_prefix       VARCHAR(128) NOT NULL,
    content_hash    VARCHAR(128) NOT NULL,
    manifest        JSONB        NOT NULL,
    status          VARCHAR(32)  NOT NULL DEFAULT 'built',
    built_at        TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    signed_at       TIMESTAMPTZ,
    signed_by       UUID,
    deployment_id   UUID         REFERENCES deployments.deployments(id) ON DELETE SET NULL,

    CONSTRAINT chk_deployment_packages_status
        CHECK (status IN ('built', 'signed', 'deployed', 'deprecated')),
    CONSTRAINT chk_packages_manifest_size
        CHECK (pg_column_size(manifest) < 1048576)
);
CREATE INDEX idx_packages_workspace_built_desc
    ON deployments.deployment_packages(workspace_id, built_at DESC);
CREATE INDEX idx_packages_proposal  ON deployments.deployment_packages(proposal_id);
CREATE INDEX idx_packages_status    ON deployments.deployment_packages(status);
CREATE INDEX idx_packages_deployment_id
    ON deployments.deployment_packages(deployment_id)
    WHERE deployment_id IS NOT NULL;

-- =============================================================================
-- Harness Schema (AI Agent Governance Layer)
-- Owner: Harness orchestration layer
-- =============================================================================
CREATE SCHEMA IF NOT EXISTS harness;

CREATE TABLE harness.cedar_policies (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    guardrail_id    UUID REFERENCES guardrails.guardrail_configs(id) ON DELETE CASCADE,
    cedar_text      TEXT NOT NULL,
    policy_store_id VARCHAR(128),
    agentcore_policy_id VARCHAR(128),
    scope_level     VARCHAR(20) NOT NULL DEFAULT 'organization',
    scope_id        UUID,
    version         INT NOT NULL DEFAULT 1,
    status          VARCHAR(20) NOT NULL DEFAULT 'draft',
    compiled_at     TIMESTAMPTZ DEFAULT NOW(),
    compiled_by     UUID
);
CREATE INDEX idx_cedar_policies_guardrail ON harness.cedar_policies(guardrail_id);
CREATE INDEX idx_cedar_policies_scope ON harness.cedar_policies(scope_level, scope_id);

CREATE TABLE harness.tool_call_decisions (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_id    UUID NOT NULL,
    session_id  UUID,
    mob_id      UUID,
    tool_name   VARCHAR(256) NOT NULL,
    tool_args   JSONB,
    decision    VARCHAR(10) NOT NULL,
    policy_ids  UUID[],
    reason      TEXT,
    latency_ms  INT,
    decided_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_tool_decisions_agent ON harness.tool_call_decisions(agent_id);
CREATE INDEX idx_tool_decisions_session ON harness.tool_call_decisions(session_id);
CREATE INDEX idx_tool_decisions_decision ON harness.tool_call_decisions(decision);
CREATE INDEX idx_tool_decisions_time ON harness.tool_call_decisions(decided_at);

CREATE TABLE harness.eval_runs (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL,
    eval_type       VARCHAR(30) NOT NULL,
    triggered_by    UUID,
    status          VARCHAR(20) NOT NULL DEFAULT 'pending',
    summary         JSONB,
    started_at      TIMESTAMPTZ,
    completed_at    TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_eval_runs_workspace ON harness.eval_runs(workspace_id);
CREATE INDEX idx_eval_runs_type ON harness.eval_runs(eval_type);
CREATE INDEX idx_eval_runs_status ON harness.eval_runs(status);

CREATE TABLE harness.eval_results (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    eval_run_id     UUID NOT NULL REFERENCES harness.eval_runs(id) ON DELETE CASCADE,
    metric_name     VARCHAR(50) NOT NULL,
    metric_value    DECIMAL(10,4),
    threshold       DECIMAL(10,4),
    passed          BOOLEAN,
    detail          JSONB,
    evaluated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_eval_results_run ON harness.eval_results(eval_run_id);
CREATE INDEX idx_eval_results_metric ON harness.eval_results(metric_name);

CREATE TABLE harness.eval_tasks (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    eval_run_id         UUID NOT NULL REFERENCES harness.eval_runs(id) ON DELETE CASCADE,
    task_description    TEXT NOT NULL,
    expected_outcome    JSONB,
    actual_outcome      JSONB,
    grader_type         VARCHAR(20) NOT NULL DEFAULT 'code',
    grader_result       JSONB,
    passed              BOOLEAN,
    tokens_used         INT,
    latency_ms          INT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_eval_tasks_run ON harness.eval_tasks(eval_run_id);

CREATE TABLE harness.session_budgets (
    session_id          UUID PRIMARY KEY,
    agent_id            UUID NOT NULL,
    workspace_id        UUID NOT NULL,
    user_id             UUID NOT NULL,
    token_budget        INT,
    token_spent         INT NOT NULL DEFAULT 0,
    cost_budget_cents   INT,
    cost_spent_cents    INT NOT NULL DEFAULT 0,
    max_steps           INT DEFAULT 50,
    steps_taken         INT NOT NULL DEFAULT 0,
    max_tool_failures   INT DEFAULT 5,
    tool_failures       INT NOT NULL DEFAULT 0,
    status              VARCHAR(20) NOT NULL DEFAULT 'active',
    paused_at           TIMESTAMPTZ,
    resumed_at          TIMESTAMPTZ,
    started_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at            TIMESTAMPTZ
);
CREATE INDEX idx_session_budgets_agent ON harness.session_budgets(agent_id);
CREATE INDEX idx_session_budgets_workspace ON harness.session_budgets(workspace_id);
CREATE INDEX idx_session_budgets_status ON harness.session_budgets(status);

CREATE TABLE harness.agent_checkpoints (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id          UUID NOT NULL,
    step_number         INT NOT NULL,
    agent_state         JSONB,
    tool_results        JSONB,
    is_rollback_point   BOOLEAN NOT NULL DEFAULT FALSE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_checkpoints_session ON harness.agent_checkpoints(session_id);

CREATE TABLE harness.bedrock_guardrail_mappings (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    a2tw_guardrail_id       UUID NOT NULL REFERENCES guardrails.guardrail_configs(id) ON DELETE CASCADE,
    bedrock_guardrail_id    VARCHAR(128) NOT NULL,
    bedrock_version         VARCHAR(20) NOT NULL DEFAULT 'DRAFT',
    synced_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (a2tw_guardrail_id)
);

CREATE TABLE harness.agentcore_resource_mappings (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    resource_type       VARCHAR(50) NOT NULL,
    a2tw_entity_type    VARCHAR(50) NOT NULL,
    a2tw_entity_id      UUID NOT NULL,
    agentcore_arn       VARCHAR(512) NOT NULL,
    agentcore_id        VARCHAR(128) NOT NULL,
    status              VARCHAR(20) NOT NULL DEFAULT 'active',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_agentcore_mappings_entity ON harness.agentcore_resource_mappings(a2tw_entity_type, a2tw_entity_id);
CREATE INDEX idx_agentcore_mappings_type ON harness.agentcore_resource_mappings(resource_type);

-- Seed admin user
INSERT INTO identity.users (id, cognito_sub, email, display_name, department, job_title, role_id, status)
VALUES ('00000000-0000-0000-0000-000000000100', 'dev-admin-001', 'admin@example.com', 'Platform Admin', 'Platform', 'Administrator', '00000000-0000-0000-0000-000000000010', 'active')
ON CONFLICT (cognito_sub) DO NOTHING;

COMMIT;
