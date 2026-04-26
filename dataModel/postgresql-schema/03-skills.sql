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
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_skill_approvals_skill_id
        FOREIGN KEY (skill_id) REFERENCES skills.skills (id) ON DELETE CASCADE,
    CONSTRAINT fk_skill_approvals_version_id
        FOREIGN KEY (version_id) REFERENCES skills.skill_versions (id) ON DELETE CASCADE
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
