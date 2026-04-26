-- =============================================================================
-- Migration 022: Department Gateway + Department-authored Tools
-- Purpose: One AgentCore gateway per department; dept admin owns MCP/skill
--          selections and Lambda-backed department tools. Global admin
--          approves dept tool submissions only.
-- Idempotent.
-- =============================================================================

BEGIN;

-- ---------------------------------------------------------------------------
-- Ensure governance.set_updated_at() exists (migrations don't source
-- dataModel/postgresql-schema/08-governance.sql so fresh installs would
-- otherwise skip every updated_at trigger below).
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
-- Table: governance.department_gateways
-- One AgentCore gateway per department. Lazy-created on first MCP/skill/tool
-- add. Every user deployment in the dept attaches to this gateway.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS governance.department_gateways (
    id                      UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    department              VARCHAR(200) NOT NULL,
    agentcore_gateway_id    VARCHAR(256) NOT NULL,
    gateway_arn             TEXT,
    role_arn                TEXT         NOT NULL,
    status                  VARCHAR(20)  NOT NULL DEFAULT 'active',
    last_synced_at          TIMESTAMPTZ,
    created_by              UUID         NOT NULL,
    created_at              TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_dept_gateway_department UNIQUE (department),
    CONSTRAINT chk_dept_gateway_status CHECK (status IN ('active', 'decommissioned'))
);

CREATE INDEX IF NOT EXISTS idx_dept_gateway_status
    ON governance.department_gateways(status);

COMMENT ON TABLE governance.department_gateways IS
    'One AgentCore gateway per department; shared by all deployed agents in that dept.';

-- ---------------------------------------------------------------------------
-- Table: governance.department_mcp_selections
-- Dept admin picks from globally approved MCPs (authorized_resources where
-- resource_type='mcp_server').
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS governance.department_mcp_selections (
    id                      UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    department              VARCHAR(200) NOT NULL,
    authorized_resource_id  UUID         NOT NULL,
    credential_mode         VARCHAR(30)  NOT NULL DEFAULT 'shared_service',
    credential_config       JSONB        NOT NULL DEFAULT '{}'::jsonb,
    status                  VARCHAR(20)  NOT NULL DEFAULT 'live',
    deprecate_until         TIMESTAMPTZ,
    selected_by             UUID         NOT NULL,
    created_at              TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_dept_mcp_sel_resource
        FOREIGN KEY (authorized_resource_id)
        REFERENCES governance.authorized_resources(id)
        ON DELETE CASCADE,
    CONSTRAINT uq_dept_mcp_selection UNIQUE (department, authorized_resource_id),
    CONSTRAINT chk_dept_mcp_cred_mode
        CHECK (credential_mode IN ('shared_service', 'per_user_oauth', 'per_user_secret')),
    CONSTRAINT chk_dept_mcp_status
        CHECK (status IN ('live', 'deprecating'))
);

CREATE INDEX IF NOT EXISTS idx_dept_mcp_sel_department
    ON governance.department_mcp_selections(department);
CREATE INDEX IF NOT EXISTS idx_dept_mcp_sel_resource
    ON governance.department_mcp_selections(authorized_resource_id);

COMMENT ON TABLE governance.department_mcp_selections IS
    'Dept admin enables globally approved MCPs for their department.';

-- ---------------------------------------------------------------------------
-- Table: governance.department_skill_selections
-- Dept admin picks from globally approved skills.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS governance.department_skill_selections (
    id                      UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    department              VARCHAR(200) NOT NULL,
    skill_id                UUID         NOT NULL,
    status                  VARCHAR(20)  NOT NULL DEFAULT 'live',
    deprecate_until         TIMESTAMPTZ,
    selected_by             UUID         NOT NULL,
    created_at              TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT fk_dept_skill_sel_skill
        FOREIGN KEY (skill_id)
        REFERENCES skills.skills(id)
        ON DELETE CASCADE,
    CONSTRAINT uq_dept_skill_selection UNIQUE (department, skill_id),
    CONSTRAINT chk_dept_skill_status
        CHECK (status IN ('live', 'deprecating'))
);

CREATE INDEX IF NOT EXISTS idx_dept_skill_sel_department
    ON governance.department_skill_selections(department);
CREATE INDEX IF NOT EXISTS idx_dept_skill_sel_skill
    ON governance.department_skill_selections(skill_id);

COMMENT ON TABLE governance.department_skill_selections IS
    'Dept admin enables globally approved skills for their department.';

-- ---------------------------------------------------------------------------
-- Table: governance.department_tools
-- Department-authored custom tools (Lambda upload or existing Lambda ARN).
-- Dept admin authors; global admin approves; dept admin publishes.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS governance.department_tools (
    id                      UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    department              VARCHAR(200) NOT NULL,
    tool_name               VARCHAR(200) NOT NULL,
    display_name            VARCHAR(256) NOT NULL,
    description             TEXT         NOT NULL DEFAULT '',
    category                VARCHAR(100),

    implementation_type     VARCHAR(30)  NOT NULL,
    lambda_arn              TEXT,
    lambda_source_s3_key    VARCHAR(512),
    runtime_config          JSONB        NOT NULL DEFAULT '{}'::jsonb,

    input_schema            JSONB        NOT NULL DEFAULT '{}'::jsonb,
    output_schema           JSONB        NOT NULL DEFAULT '{}'::jsonb,

    status                  VARCHAR(20)  NOT NULL DEFAULT 'draft',
    deprecate_until         TIMESTAMPTZ,

    created_by              UUID         NOT NULL,
    created_at              TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_dept_tool_name UNIQUE (department, tool_name),
    CONSTRAINT chk_dept_tool_impl_type
        CHECK (implementation_type IN ('lambda_upload', 'lambda_arn')),
    CONSTRAINT chk_dept_tool_status
        CHECK (status IN ('draft', 'pending_approval', 'approved', 'rejected',
                          'live', 'deprecating', 'removed')),
    CONSTRAINT chk_dept_tool_name_len
        CHECK (char_length(tool_name) >= 1 AND char_length(tool_name) <= 200),
    CONSTRAINT chk_dept_tool_runtime_config_size
        CHECK (pg_column_size(runtime_config) < 32768)
);

CREATE INDEX IF NOT EXISTS idx_dept_tools_department
    ON governance.department_tools(department);
CREATE INDEX IF NOT EXISTS idx_dept_tools_status
    ON governance.department_tools(status);
CREATE INDEX IF NOT EXISTS idx_dept_tools_dept_status
    ON governance.department_tools(department, status);

COMMENT ON TABLE governance.department_tools IS
    'Department-authored Lambda-backed tools. Global admin approves, dept admin publishes to gateway.';

-- ---------------------------------------------------------------------------
-- Table: governance.dept_tool_approval_requests
-- Global admin reviews these.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS governance.dept_tool_approval_requests (
    id                      UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    department_tool_id      UUID         NOT NULL,
    requested_by            UUID         NOT NULL,
    reason                  VARCHAR(100),
    submission_notes        TEXT,
    status                  VARCHAR(20)  NOT NULL DEFAULT 'pending',
    reviewer_id             UUID,
    review_comment          TEXT,
    scan_result             JSONB,
    created_at              TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    reviewed_at             TIMESTAMPTZ,

    CONSTRAINT fk_dept_tool_approval_tool
        FOREIGN KEY (department_tool_id)
        REFERENCES governance.department_tools(id)
        ON DELETE CASCADE,
    CONSTRAINT chk_dept_tool_approval_status
        CHECK (status IN ('pending', 'approved', 'rejected', 'withdrawn'))
);

CREATE INDEX IF NOT EXISTS idx_dept_tool_approval_tool
    ON governance.dept_tool_approval_requests(department_tool_id);
CREATE INDEX IF NOT EXISTS idx_dept_tool_approval_status
    ON governance.dept_tool_approval_requests(status);
CREATE INDEX IF NOT EXISTS idx_dept_tool_approval_pending
    ON governance.dept_tool_approval_requests(created_at)
    WHERE status = 'pending';

COMMENT ON TABLE governance.dept_tool_approval_requests IS
    'Global admin approval queue for department-authored tools.';

-- ---------------------------------------------------------------------------
-- Table: governance.dept_tool_removal_audit
-- Audit record for any selection/tool removal with impact snapshot.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS governance.dept_tool_removal_audit (
    id                      UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    department              VARCHAR(200) NOT NULL,
    resource_kind           VARCHAR(30)  NOT NULL,
    resource_ref            VARCHAR(256) NOT NULL,
    resource_name           VARCHAR(256),
    removed_by              UUID         NOT NULL,
    mitigation_mode         VARCHAR(30)  NOT NULL,
    deprecate_window_days   INTEGER,
    connected_systems_at_removal INTEGER  NOT NULL DEFAULT 0,
    impact_snapshot         JSONB        NOT NULL DEFAULT '{}'::jsonb,
    created_at              TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_removal_resource_kind
        CHECK (resource_kind IN ('mcp_selection', 'skill_selection', 'dept_tool')),
    CONSTRAINT chk_removal_mode
        CHECK (mitigation_mode IN ('deprecate_with_window', 'remove_now',
                                   'replace_with', 'notify_users_and_hold'))
);

CREATE INDEX IF NOT EXISTS idx_dept_removal_audit_dept
    ON governance.dept_tool_removal_audit(department);
CREATE INDEX IF NOT EXISTS idx_dept_removal_audit_created
    ON governance.dept_tool_removal_audit(created_at DESC);

COMMENT ON TABLE governance.dept_tool_removal_audit IS
    'Audit trail for removals of dept MCP/skill selections and dept tools.';

-- ---------------------------------------------------------------------------
-- Approvals: enforce single pending request per dept tool (Fix #7).
-- ---------------------------------------------------------------------------
CREATE UNIQUE INDEX IF NOT EXISTS uq_dept_tool_approval_pending_one
    ON governance.dept_tool_approval_requests(department_tool_id)
    WHERE status = 'pending';

-- ---------------------------------------------------------------------------
-- Backfill status on any pre-existing rows. DEFAULT only fires for new
-- inserts; a partial-run recovery (tables created, but then rolled back
-- before this migration's own UPDATEs ran) could leave NULLs that violate
-- the NOT NULL constraint on re-run. Defensive.
-- ---------------------------------------------------------------------------
UPDATE governance.department_mcp_selections   SET status = 'live' WHERE status IS NULL;
UPDATE governance.department_skill_selections SET status = 'live' WHERE status IS NULL;
UPDATE governance.department_tools            SET status = 'draft' WHERE status IS NULL;

-- ---------------------------------------------------------------------------
-- Covering index so (dept, status='active') lookups on department_gateways
-- don't fall back to the UNIQUE(department) index and re-filter.
-- ---------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_dept_gateway_dept_status
    ON governance.department_gateways(department, status);

-- ---------------------------------------------------------------------------
-- Workspace department pinning (Fix #6): remember the department the
-- workspace was built against so dept transfers don't break deployments.
-- ---------------------------------------------------------------------------
ALTER TABLE workspaces.workspaces
    ADD COLUMN IF NOT EXISTS department VARCHAR(200);

CREATE INDEX IF NOT EXISTS idx_workspaces_department
    ON workspaces.workspaces(department);

-- Composite index so queries like
--   SELECT COALESCE(w.department, u.department) FROM workspaces w JOIN users u ...
-- (see build_orchestrator._step_gateway) can use an index-only lookup
-- for the common NULL-department case on large workspaces tables.
CREATE INDEX IF NOT EXISTS idx_workspaces_user_null_dept
    ON workspaces.workspaces(user_id)
    WHERE department IS NULL;

-- Backfill existing rows. NOTE: this migration wraps everything in a single
-- BEGIN/COMMIT, so a row-by-row loop would NOT release locks between
-- iterations — the backfill always holds row locks until the final commit.
-- For very large workspaces.workspaces tables (>100k rows), consider
-- skipping this UPDATE here (comment out) and running a batched backfill
-- script outside the migration. Lock+statement timeouts below ensure the
-- migration fails fast rather than freezing the whole DB if it can't grab
-- locks quickly.
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

UPDATE workspaces.workspaces w
   SET department = u.department
  FROM identity.users u
 WHERE w.user_id = u.id
   AND w.department IS NULL
   AND u.department IS NOT NULL;

-- ---------------------------------------------------------------------------
-- updated_at triggers (set_updated_at was just created above, so safe).
-- ---------------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_dept_gateway_updated_at') THEN
        CREATE TRIGGER trg_dept_gateway_updated_at
            BEFORE UPDATE ON governance.department_gateways
            FOR EACH ROW EXECUTE FUNCTION governance.set_updated_at();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_dept_mcp_sel_updated_at') THEN
        CREATE TRIGGER trg_dept_mcp_sel_updated_at
            BEFORE UPDATE ON governance.department_mcp_selections
            FOR EACH ROW EXECUTE FUNCTION governance.set_updated_at();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_dept_skill_sel_updated_at') THEN
        CREATE TRIGGER trg_dept_skill_sel_updated_at
            BEFORE UPDATE ON governance.department_skill_selections
            FOR EACH ROW EXECUTE FUNCTION governance.set_updated_at();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_dept_tools_updated_at') THEN
        CREATE TRIGGER trg_dept_tools_updated_at
            BEFORE UPDATE ON governance.department_tools
            FOR EACH ROW EXECUTE FUNCTION governance.set_updated_at();
    END IF;
END $$;

-- ---------------------------------------------------------------------------
-- L4: status-enum asymmetry.
--
-- department_tools uses ('draft','pending_approval','approved','rejected',
-- 'live','deprecating','removed') — 'removed' is a soft-delete tombstone so
-- we retain the tool_name→lambda_arn history for audit even after the dept
-- admin takes it off the gateway.
--
-- department_mcp_selections and department_skill_selections only model
-- ('live','deprecating') — remove_now there DELETEs the row entirely,
-- because the catalog row (authorized_resources / skills) is the permanent
-- record; the selection is a cheap pointer that doesn't need a tombstone.
-- ---------------------------------------------------------------------------

-- L5: pair 'deprecating' status with a non-null deprecate_until so the
-- runtime can unambiguously decide when to remove the target. Code sets
-- deprecate_until when transitioning to 'deprecating', but the constraint
-- guards against direct SQL that flips status without setting the window.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_dept_mcp_deprecate_pair') THEN
        ALTER TABLE governance.department_mcp_selections
            ADD CONSTRAINT chk_dept_mcp_deprecate_pair
            CHECK (status != 'deprecating' OR deprecate_until IS NOT NULL);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_dept_skill_deprecate_pair') THEN
        ALTER TABLE governance.department_skill_selections
            ADD CONSTRAINT chk_dept_skill_deprecate_pair
            CHECK (status != 'deprecating' OR deprecate_until IS NOT NULL);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_dept_tools_deprecate_pair') THEN
        ALTER TABLE governance.department_tools
            ADD CONSTRAINT chk_dept_tools_deprecate_pair
            CHECK (status != 'deprecating' OR deprecate_until IS NOT NULL);
    END IF;
END $$;

-- ---------------------------------------------------------------------------
-- M2: tool status transition trigger.
-- Enforces the state machine so direct UPDATEs (ops console, migration
-- scripts, anything bypassing the router) cannot jump tools out of the
-- approval workflow.
--
-- Allowed edges:
--   draft          → pending_approval, rejected
--   pending_approval → approved, rejected
--   approved       → live, rejected
--   live           → deprecating, removed
--   deprecating    → live, removed        (cancel or finish deprecation)
--   rejected       → draft, pending_approval   (resubmission)
--   removed        → (terminal)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION governance.validate_dept_tool_transition()
RETURNS TRIGGER AS $$
DECLARE
    allowed BOOLEAN := FALSE;
BEGIN
    IF NEW.status = OLD.status THEN
        RETURN NEW;
    END IF;

    allowed := CASE OLD.status
        WHEN 'draft'            THEN NEW.status IN ('pending_approval', 'rejected')
        WHEN 'pending_approval' THEN NEW.status IN ('approved', 'rejected')
        WHEN 'approved'         THEN NEW.status IN ('live', 'rejected')
        WHEN 'live'             THEN NEW.status IN ('deprecating', 'removed')
        WHEN 'deprecating'      THEN NEW.status IN ('live', 'removed')
        WHEN 'rejected'         THEN NEW.status IN ('draft', 'pending_approval')
        WHEN 'removed'          THEN FALSE
        ELSE FALSE
    END;

    IF NOT allowed THEN
        RAISE EXCEPTION
            'dept_tool transition not allowed: % -> %', OLD.status, NEW.status;
    END IF;

    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_dept_tools_transition') THEN
        CREATE TRIGGER trg_dept_tools_transition
            BEFORE UPDATE OF status ON governance.department_tools
            FOR EACH ROW EXECUTE FUNCTION governance.validate_dept_tool_transition();
    END IF;
END $$;

-- ---------------------------------------------------------------------------
-- CASCADE audit: when a global admin deletes a catalog row (authorized
-- resource, skill) the FK above CASCADEs and silently wipes dept
-- selections. Capture an audit row so dept admins can see why the
-- selection disappeared. We use AFTER DELETE so the cascade has
-- completed and the row is gone from the selection table.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION governance.audit_mcp_selection_delete()
RETURNS TRIGGER AS $$
BEGIN
    INSERT INTO governance.dept_tool_removal_audit
        (department, resource_kind, resource_ref, resource_name,
         removed_by, mitigation_mode, deprecate_window_days,
         connected_systems_at_removal, impact_snapshot)
    VALUES
        (OLD.department, 'mcp_selection', OLD.id::text, NULL,
         OLD.selected_by, 'remove_now', NULL,
         0, jsonb_build_object('cascade_from_catalog', TRUE));
    RETURN OLD;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION governance.audit_skill_selection_delete()
RETURNS TRIGGER AS $$
BEGIN
    INSERT INTO governance.dept_tool_removal_audit
        (department, resource_kind, resource_ref, resource_name,
         removed_by, mitigation_mode, deprecate_window_days,
         connected_systems_at_removal, impact_snapshot)
    VALUES
        (OLD.department, 'skill_selection', OLD.id::text, NULL,
         OLD.selected_by, 'remove_now', NULL,
         0, jsonb_build_object('cascade_from_catalog', TRUE));
    RETURN OLD;
END;
$$ LANGUAGE plpgsql;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_dept_mcp_sel_audit_delete') THEN
        CREATE TRIGGER trg_dept_mcp_sel_audit_delete
            AFTER DELETE ON governance.department_mcp_selections
            FOR EACH ROW EXECUTE FUNCTION governance.audit_mcp_selection_delete();
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = 'trg_dept_skill_sel_audit_delete') THEN
        CREATE TRIGGER trg_dept_skill_sel_audit_delete
            AFTER DELETE ON governance.department_skill_selections
            FOR EACH ROW EXECUTE FUNCTION governance.audit_skill_selection_delete();
    END IF;
END $$;

COMMIT;
