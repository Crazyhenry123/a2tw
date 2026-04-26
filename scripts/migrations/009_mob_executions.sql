-- =============================================================================
-- Migration 009: MOB Execution Tracking
-- Purpose: Track MOB execution runs and per-agent steps within each execution.
-- =============================================================================

BEGIN;

CREATE TABLE mobs.mob_executions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    mob_id          UUID NOT NULL REFERENCES mobs.mobs(id) ON DELETE CASCADE,
    user_id         UUID NOT NULL,
    task_input      JSONB NOT NULL,
    status          VARCHAR(20) NOT NULL DEFAULT 'pending',
    result          JSONB,
    error           TEXT,
    steps_completed INT NOT NULL DEFAULT 0,
    total_steps     INT NOT NULL DEFAULT 0,
    started_at      TIMESTAMPTZ,
    completed_at    TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_mob_executions_mob ON mobs.mob_executions(mob_id);
CREATE INDEX idx_mob_executions_status ON mobs.mob_executions(status);
CREATE INDEX idx_mob_executions_user ON mobs.mob_executions(user_id);

CREATE TABLE mobs.mob_execution_steps (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    execution_id    UUID NOT NULL REFERENCES mobs.mob_executions(id) ON DELETE CASCADE,
    agent_id        UUID NOT NULL,
    agent_name      VARCHAR(200),
    step_number     INT NOT NULL,
    role_in_mob     VARCHAR(100),
    input           JSONB,
    output          JSONB,
    status          VARCHAR(20) NOT NULL DEFAULT 'pending',
    error           TEXT,
    tokens_used     INT,
    latency_ms      INT,
    started_at      TIMESTAMPTZ,
    completed_at    TIMESTAMPTZ
);

CREATE INDEX idx_mob_exec_steps_execution ON mobs.mob_execution_steps(execution_id);
CREATE INDEX idx_mob_exec_steps_agent ON mobs.mob_execution_steps(agent_id);

COMMIT;
