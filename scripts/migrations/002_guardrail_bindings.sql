-- Migration 002: Create guardrails.agent_guardrail_bindings junction table
-- Phase 7: Mandatory guardrail enforcement

BEGIN;

CREATE TABLE IF NOT EXISTS guardrails.agent_guardrail_bindings (
    agent_id        UUID        NOT NULL,
    guardrail_id    UUID        NOT NULL,
    bound_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT pk_agent_guardrail_bindings PRIMARY KEY (agent_id, guardrail_id),
    CONSTRAINT fk_agb_guardrail_id
        FOREIGN KEY (guardrail_id) REFERENCES guardrails.guardrail_configs(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_agb_guardrail_id
    ON guardrails.agent_guardrail_bindings(guardrail_id);
CREATE INDEX IF NOT EXISTS idx_agb_agent_id
    ON guardrails.agent_guardrail_bindings(agent_id);

COMMIT;
