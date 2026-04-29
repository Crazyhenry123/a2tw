-- Migration 027: package_escalations
--
-- Phase 5.1c: when the repair agent hits findings it cannot resolve
-- without human input (not_approved skill, dept_unknown, etc.), it
-- opens an escalation row. Dept admins see it in their approval inbox
-- and either authorize the missing skill, point the user at a
-- workaround, or reject.

CREATE TYPE governance.escalation_status AS ENUM (
    'open',
    'acknowledged',
    'resolved',
    'dismissed'
);

CREATE TABLE governance.package_escalations (
    id                  UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    pkg_id              UUID         NOT NULL,            -- FK: deployments.deployment_packages (app-layer)
    proposal_id         UUID         NOT NULL,            -- FK: generator.system_proposals (app-layer)
    workspace_id        UUID         NOT NULL,            -- FK: workspaces.workspaces (app-layer)
    department          TEXT,                             -- denormalized for inbox filtering
    opened_by           UUID         NOT NULL,            -- FK: identity.users (app-layer); the user who owned the repair job
    opened_by_agent     BOOLEAN      NOT NULL DEFAULT TRUE,  -- false if opened via "Escalate" UI button
    reason              TEXT         NOT NULL,            -- one of: not_approved | not_live_in_dept | incomplete_definition | dept_unknown | user_submitted | other
    summary             TEXT         NOT NULL,            -- one-line human-readable summary
    residual_findings   JSONB        NOT NULL DEFAULT '[]'::jsonb,
    suggested_action    TEXT         NOT NULL DEFAULT '',
    status              governance.escalation_status NOT NULL DEFAULT 'open',
    resolved_at         TIMESTAMPTZ,
    resolved_by         UUID,                             -- FK: identity.users (app-layer)
    resolution_note     TEXT,
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE governance.package_escalations IS
    'Repair-agent escalations: unfixable findings handed off to dept admin.';

CREATE INDEX idx_pkg_esc_pkg_id        ON governance.package_escalations (pkg_id);
CREATE INDEX idx_pkg_esc_workspace_id  ON governance.package_escalations (workspace_id);
CREATE INDEX idx_pkg_esc_opened_by     ON governance.package_escalations (opened_by);
CREATE INDEX idx_pkg_esc_department    ON governance.package_escalations (department);
CREATE INDEX idx_pkg_esc_status        ON governance.package_escalations (status);

-- Partial index: open inbox queue (what dept admins poll)
CREATE INDEX idx_pkg_esc_open
    ON governance.package_escalations (department, created_at)
    WHERE status = 'open';

-- Only one open escalation per (pkg, reason) — the agent shouldn't
-- file duplicates if a rebuild loops around and hits the same block.
CREATE UNIQUE INDEX uq_pkg_esc_open_one_per_pkg_reason
    ON governance.package_escalations (pkg_id, reason)
    WHERE status = 'open';

CREATE TRIGGER trg_pkg_escalations_updated_at
    BEFORE UPDATE ON governance.package_escalations
    FOR EACH ROW EXECUTE FUNCTION identity.set_updated_at();
