-- Migration 011: Add agent_tool_bindings and mob_tools join tables
-- Depends on: 10-tools.sql schema, 02-agents.sql schema, 04-mobs.sql schema

BEGIN;

-- ---------------------------------------------------------------------------
-- Table: agent_tool_bindings (many-to-many: agent <-> tool)
-- Mirrors agents.agent_skill_bindings pattern
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS agents.agent_tool_bindings (
    agent_id    UUID        NOT NULL,
    tool_id     UUID        NOT NULL,                             -- FK: tools.tools (app-layer)
    bound_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_agent_tool_bindings PRIMARY KEY (agent_id, tool_id),
    CONSTRAINT fk_agent_tool_bindings_agent_id
        FOREIGN KEY (agent_id) REFERENCES agents.agents (id) ON DELETE CASCADE
);

COMMENT ON TABLE  agents.agent_tool_bindings           IS 'Junction table: binds AgentCore gateway tools to agents.';
COMMENT ON COLUMN agents.agent_tool_bindings.tool_id   IS 'FK: tools.tools (app-layer).';

CREATE INDEX IF NOT EXISTS idx_agent_tool_bindings_tool_id
    ON agents.agent_tool_bindings (tool_id);
CREATE INDEX IF NOT EXISTS idx_agent_tool_bindings_agent_id
    ON agents.agent_tool_bindings (agent_id);

-- ---------------------------------------------------------------------------
-- Table: mob_tools (many-to-many: mob <-> tool)
-- Mirrors mobs.mob_mcp_servers pattern
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS mobs.mob_tools (
    mob_id          UUID        NOT NULL,
    tool_id         UUID        NOT NULL,                         -- FK: tools.tools (app-layer)
    resource_name   VARCHAR(256) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_mob_tools PRIMARY KEY (mob_id, tool_id),
    CONSTRAINT fk_mob_tools_mob_id
        FOREIGN KEY (mob_id) REFERENCES mobs.mobs (id) ON DELETE CASCADE
);

COMMENT ON TABLE  mobs.mob_tools           IS 'Links MOBs to AgentCore gateway tools from the tool registry.';
COMMENT ON COLUMN mobs.mob_tools.tool_id   IS 'FK: tools.tools (app-layer).';

CREATE INDEX IF NOT EXISTS idx_mob_tools_tool_id
    ON mobs.mob_tools (tool_id);
CREATE INDEX IF NOT EXISTS idx_mob_tools_mob_id
    ON mobs.mob_tools (mob_id);

COMMIT;
