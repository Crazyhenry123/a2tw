-- =============================================================================
-- Migration 007: Harness Schema
-- Purpose: Add harness tables for AI agent governance, evaluation, budgets,
--          Cedar policies, and tool-call decision logging.
-- Owner Service: Harness (cross-cutting governance layer)
-- =============================================================================

BEGIN;

-- ---------------------------------------------------------------------------
-- Deployments Schema (was previously in-memory only)
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS deployments;

CREATE TABLE deployments.deployments (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    proposal_id         UUID NOT NULL,
    workspace_id        UUID NOT NULL,
    user_id             UUID NOT NULL,
    status              VARCHAR(20) NOT NULL DEFAULT 'building',
    current_step        VARCHAR(50),
    error               TEXT,
    agentcore_resources JSONB DEFAULT '{}',
    started_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at        TIMESTAMPTZ
);

CREATE INDEX idx_deployments_workspace ON deployments.deployments(workspace_id);
CREATE INDEX idx_deployments_user ON deployments.deployments(user_id);
CREATE INDEX idx_deployments_status ON deployments.deployments(status);

-- ---------------------------------------------------------------------------
-- Harness Schema
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS harness;

-- ---------------------------------------------------------------------------
-- Cedar Policies (compiled from guardrail configs → AgentCore Policy)
-- ---------------------------------------------------------------------------
CREATE TABLE harness.cedar_policies (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    guardrail_id    UUID REFERENCES guardrails.guardrail_configs(id) ON DELETE CASCADE,
    cedar_text      TEXT NOT NULL,
    policy_store_id VARCHAR(128),        -- AgentCore policy engine ID
    agentcore_policy_id VARCHAR(128),    -- AgentCore policy ID after creation
    scope_level     VARCHAR(20) NOT NULL DEFAULT 'organization',
                    -- 'organization', 'department', 'workspace', 'mob', 'agent'
    scope_id        UUID,
    version         INT NOT NULL DEFAULT 1,
    status          VARCHAR(20) NOT NULL DEFAULT 'draft',
                    -- 'draft', 'active', 'inactive'
    compiled_at     TIMESTAMPTZ DEFAULT NOW(),
    compiled_by     UUID
);

CREATE INDEX idx_cedar_policies_guardrail ON harness.cedar_policies(guardrail_id);
CREATE INDEX idx_cedar_policies_scope ON harness.cedar_policies(scope_level, scope_id);

-- ---------------------------------------------------------------------------
-- Tool Call Decisions (audit trail for every policy-gated tool invocation)
-- ---------------------------------------------------------------------------
CREATE TABLE harness.tool_call_decisions (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_id    UUID NOT NULL,
    session_id  UUID,
    mob_id      UUID,
    tool_name   VARCHAR(256) NOT NULL,
    tool_args   JSONB,
    decision    VARCHAR(10) NOT NULL,    -- ALLOW, DENY, DEFER, STEP_UP, MODIFY
    policy_ids  UUID[],                  -- which policies contributed to decision
    reason      TEXT,                    -- human-readable reason for deny/step_up
    latency_ms  INT,
    decided_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_tool_decisions_agent ON harness.tool_call_decisions(agent_id);
CREATE INDEX idx_tool_decisions_session ON harness.tool_call_decisions(session_id);
CREATE INDEX idx_tool_decisions_decision ON harness.tool_call_decisions(decision);
CREATE INDEX idx_tool_decisions_time ON harness.tool_call_decisions(decided_at);

-- ---------------------------------------------------------------------------
-- Evaluation Runs
-- ---------------------------------------------------------------------------
CREATE TABLE harness.eval_runs (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id    UUID NOT NULL,
    eval_type       VARCHAR(30) NOT NULL,
                    -- 'pre_deploy', 'runtime_sample', 'regression', 'red_team'
    triggered_by    UUID,                -- user who triggered (NULL = automatic)
    status          VARCHAR(20) NOT NULL DEFAULT 'pending',
                    -- 'pending', 'running', 'completed', 'failed'
    summary         JSONB,               -- overall pass/fail + metric summary
    started_at      TIMESTAMPTZ,
    completed_at    TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_eval_runs_workspace ON harness.eval_runs(workspace_id);
CREATE INDEX idx_eval_runs_type ON harness.eval_runs(eval_type);
CREATE INDEX idx_eval_runs_status ON harness.eval_runs(status);

-- ---------------------------------------------------------------------------
-- Evaluation Results (per-metric scores within a run)
-- ---------------------------------------------------------------------------
CREATE TABLE harness.eval_results (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    eval_run_id     UUID NOT NULL REFERENCES harness.eval_runs(id) ON DELETE CASCADE,
    metric_name     VARCHAR(50) NOT NULL,
                    -- 'task_completion', 'tool_accuracy', 'safety_score',
                    -- 'grounding_score', 'cost_per_task', 'latency_p99',
                    -- 'injection_resilience'
    metric_value    DECIMAL(10,4),
    threshold       DECIMAL(10,4),       -- pass/fail threshold
    passed          BOOLEAN,
    detail          JSONB,               -- metric-specific breakdown
    evaluated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_eval_results_run ON harness.eval_results(eval_run_id);
CREATE INDEX idx_eval_results_metric ON harness.eval_results(metric_name);

-- ---------------------------------------------------------------------------
-- Evaluation Tasks (individual test tasks within a run)
-- ---------------------------------------------------------------------------
CREATE TABLE harness.eval_tasks (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    eval_run_id         UUID NOT NULL REFERENCES harness.eval_runs(id) ON DELETE CASCADE,
    task_description    TEXT NOT NULL,
    expected_outcome    JSONB,
    actual_outcome      JSONB,
    grader_type         VARCHAR(20) NOT NULL DEFAULT 'code',
                        -- 'code', 'llm_judge', 'human'
    grader_result       JSONB,           -- grader output + reasoning
    passed              BOOLEAN,
    tokens_used         INT,
    latency_ms          INT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_eval_tasks_run ON harness.eval_tasks(eval_run_id);

-- ---------------------------------------------------------------------------
-- Session Budgets (token/cost/step limits per agent session)
-- ---------------------------------------------------------------------------
CREATE TABLE harness.session_budgets (
    session_id          UUID PRIMARY KEY,
    agent_id            UUID NOT NULL,
    workspace_id        UUID NOT NULL,
    user_id             UUID NOT NULL,

    -- Budget dimensions
    token_budget        INT,
    token_spent         INT NOT NULL DEFAULT 0,
    cost_budget_cents   INT,
    cost_spent_cents    INT NOT NULL DEFAULT 0,
    max_steps           INT DEFAULT 50,
    steps_taken         INT NOT NULL DEFAULT 0,
    max_tool_failures   INT DEFAULT 5,
    tool_failures       INT NOT NULL DEFAULT 0,

    -- Status
    status              VARCHAR(20) NOT NULL DEFAULT 'active',
                        -- 'active', 'budget_exceeded', 'completed', 'killed'
    paused_at           TIMESTAMPTZ,     -- when budget was hit
    resumed_at          TIMESTAMPTZ,     -- when admin approved continuation

    started_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at            TIMESTAMPTZ
);

CREATE INDEX idx_session_budgets_agent ON harness.session_budgets(agent_id);
CREATE INDEX idx_session_budgets_workspace ON harness.session_budgets(workspace_id);
CREATE INDEX idx_session_budgets_status ON harness.session_budgets(status);

-- ---------------------------------------------------------------------------
-- Agent Checkpoints (rollback points for multi-step tasks)
-- ---------------------------------------------------------------------------
CREATE TABLE harness.agent_checkpoints (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id          UUID NOT NULL,
    step_number         INT NOT NULL,
    agent_state         JSONB,           -- serialized agent context
    tool_results        JSONB,           -- completed tool outputs
    is_rollback_point   BOOLEAN NOT NULL DEFAULT FALSE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_checkpoints_session ON harness.agent_checkpoints(session_id);

-- ---------------------------------------------------------------------------
-- Bedrock Guardrail Mappings (link A2TW guardrails → Bedrock guardrail IDs)
-- ---------------------------------------------------------------------------
CREATE TABLE harness.bedrock_guardrail_mappings (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    a2tw_guardrail_id       UUID NOT NULL REFERENCES guardrails.guardrail_configs(id) ON DELETE CASCADE,
    bedrock_guardrail_id    VARCHAR(128) NOT NULL,
    bedrock_version         VARCHAR(20) NOT NULL DEFAULT 'DRAFT',
    synced_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (a2tw_guardrail_id)
);

-- ---------------------------------------------------------------------------
-- AgentCore Resource Mappings (link A2TW entities → AgentCore resource ARNs)
-- ---------------------------------------------------------------------------
CREATE TABLE harness.agentcore_resource_mappings (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    resource_type       VARCHAR(50) NOT NULL,
                        -- 'runtime', 'runtime_endpoint', 'gateway', 'policy_engine',
                        -- 'policy', 'memory', 'registry', 'workload_identity', 'evaluator'
    a2tw_entity_type    VARCHAR(50) NOT NULL,
                        -- 'workspace', 'mob', 'agent', 'guardrail', 'skill'
    a2tw_entity_id      UUID NOT NULL,
    agentcore_arn       VARCHAR(512) NOT NULL,
    agentcore_id        VARCHAR(128) NOT NULL,
    status              VARCHAR(20) NOT NULL DEFAULT 'active',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_agentcore_mappings_entity ON harness.agentcore_resource_mappings(a2tw_entity_type, a2tw_entity_id);
CREATE INDEX idx_agentcore_mappings_type ON harness.agentcore_resource_mappings(resource_type);

COMMIT;
