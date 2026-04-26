-- =============================================================================
-- Agent2TheWorld — Purge All Demo Data
-- Removes all records with d0000000- prefix in reverse FK order
-- Run: psql -f scripts/purge-demo-data.sql  OR  via ECS run-task
-- =============================================================================
BEGIN;

-- Phase 1: Junction tables and leaves
DELETE FROM agents.agent_skill_bindings WHERE agent_id::text LIKE 'd0000000%';
DELETE FROM mobs.mob_members WHERE mob_id::text LIKE 'd0000000%';
DELETE FROM mobs.mob_knowledge_bases WHERE mob_id::text LIKE 'd0000000%';
DELETE FROM workspaces.workspace_mobs WHERE workspace_id::text LIKE 'd0000000%';

-- Phase 2: 1:1 config tables
DELETE FROM agents.agent_harnesses WHERE agent_id::text LIKE 'd0000000%';
DELETE FROM mobs.mob_memory_configs WHERE mob_id::text LIKE 'd0000000%';
DELETE FROM mobs.mob_sandbox_configs WHERE mob_id::text LIKE 'd0000000%';
DELETE FROM mobs.mob_harnesses WHERE mob_id::text LIKE 'd0000000%';
DELETE FROM workspaces.workspace_memory_configs WHERE workspace_id::text LIKE 'd0000000%';
DELETE FROM workspaces.workspace_validation_configs WHERE workspace_id::text LIKE 'd0000000%';
DELETE FROM workspaces.workspace_observability_configs WHERE workspace_id::text LIKE 'd0000000%';
DELETE FROM generator.expert_agent_configs WHERE workspace_id::text LIKE 'd0000000%';

-- Phase 3: Generator tables
DELETE FROM generator.agent_memories WHERE id::text LIKE 'd0000000%';
DELETE FROM generator.generation_sessions WHERE id::text LIKE 'd0000000%';
DELETE FROM generator.system_proposals WHERE id::text LIKE 'd0000000%';

-- Phase 4: Guardrails
DELETE FROM guardrails.guardrail_violations WHERE guardrail_id::text LIKE 'd0000000%';
DELETE FROM guardrails.guardrail_templates WHERE id::text LIKE 'd0000000%';
DELETE FROM guardrails.guardrail_configs WHERE id::text LIKE 'd0000000%';

-- Phase 5: Governance
DELETE FROM governance.department_resource_selections WHERE id::text LIKE 'd0000000%';
DELETE FROM governance.authorized_resources WHERE id::text LIKE 'd0000000%';
DELETE FROM governance.department_knowledge_bases WHERE id::text LIKE 'd0000000%';
DELETE FROM governance.department_throttles WHERE department IN ('Engineering', 'Analytics', 'Operations');
DELETE FROM governance.compliance_scores WHERE user_id::text LIKE 'd0000000%';
DELETE FROM governance.scan_findings WHERE user_id::text LIKE 'd0000000%';
DELETE FROM governance.scan_results WHERE id::text LIKE 'd0000000%';

-- Phase 6: Skills
DELETE FROM skills.skill_approvals WHERE skill_id::text LIKE 'd0000000%';
DELETE FROM skills.skill_versions WHERE skill_id::text LIKE 'd0000000%';
DELETE FROM skills.skills WHERE id::text LIKE 'd0000000%';

-- Phase 7: Core resources
DELETE FROM workspaces.workspaces WHERE id::text LIKE 'd0000000%';
DELETE FROM mobs.mobs WHERE id::text LIKE 'd0000000%';
DELETE FROM agents.agents WHERE id::text LIKE 'd0000000%';

-- Phase 8: Identity
DELETE FROM identity.quota_usage WHERE user_id::text LIKE 'd0000000%';
DELETE FROM identity.users WHERE id::text LIKE 'd0000000%';

-- Phase 9: Memory quotas (keyed by department name, not UUID)
DELETE FROM generator.memory_quotas WHERE department IN ('Engineering', 'Analytics', 'Operations');

COMMIT;

-- Verify
SELECT 'Users remaining' AS check, COUNT(*) FROM identity.users WHERE id::text LIKE 'd0000000%'
UNION ALL
SELECT 'Agents remaining', COUNT(*) FROM agents.agents WHERE id::text LIKE 'd0000000%'
UNION ALL
SELECT 'Skills remaining', COUNT(*) FROM skills.skills WHERE id::text LIKE 'd0000000%'
UNION ALL
SELECT 'MOBs remaining', COUNT(*) FROM mobs.mobs WHERE id::text LIKE 'd0000000%'
UNION ALL
SELECT 'Workspaces remaining', COUNT(*) FROM workspaces.workspaces WHERE id::text LIKE 'd0000000%';
