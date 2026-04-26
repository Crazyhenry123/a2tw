-- Migration 011: Change skill_id from UUID to VARCHAR in agent_skill_bindings
-- Reason: Skills can come from skills.skills (UUID) or governance.authorized_resources (string ID like 'frontend-design')
BEGIN;

-- Drop the primary key and index first
ALTER TABLE agents.agent_skill_bindings DROP CONSTRAINT pk_agent_skill_bindings;
DROP INDEX IF EXISTS agents.idx_agent_skill_bindings_skill_id;

-- Change column type
ALTER TABLE agents.agent_skill_bindings ALTER COLUMN skill_id TYPE VARCHAR(256) USING skill_id::text;

-- Recreate primary key and index
ALTER TABLE agents.agent_skill_bindings ADD CONSTRAINT pk_agent_skill_bindings PRIMARY KEY (agent_id, skill_id);
CREATE INDEX idx_agent_skill_bindings_skill_id ON agents.agent_skill_bindings (skill_id);

COMMIT;
