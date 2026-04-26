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
