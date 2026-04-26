-- Migration 001: Create governance.audit_events table
-- Phase 4: Real audit event capture replacing mock data

BEGIN;

CREATE TABLE IF NOT EXISTS governance.audit_events (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_id        UUID        NOT NULL,
    actor_email     VARCHAR(320),
    actor_role      VARCHAR(120),
    action          VARCHAR(200) NOT NULL,
    resource_type   VARCHAR(100) NOT NULL,
    resource_id     VARCHAR(256),
    department      VARCHAR(200),
    details         JSONB       NOT NULL DEFAULT '{}'::jsonb,
    ip_address      VARCHAR(45),
    occurred_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_events_actor_id
    ON governance.audit_events(actor_id);
CREATE INDEX IF NOT EXISTS idx_audit_events_action
    ON governance.audit_events(action);
CREATE INDEX IF NOT EXISTS idx_audit_events_resource
    ON governance.audit_events(resource_type, resource_id);
CREATE INDEX IF NOT EXISTS idx_audit_events_department
    ON governance.audit_events(department);
CREATE INDEX IF NOT EXISTS idx_audit_events_occurred_at
    ON governance.audit_events(occurred_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_events_actor_recent
    ON governance.audit_events(actor_id, occurred_at DESC);

COMMIT;
