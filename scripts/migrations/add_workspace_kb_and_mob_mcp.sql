-- Migration: Add workspace_knowledge_bases and mob_mcp_servers join tables
-- Run against the a2tw-dev Aurora cluster

BEGIN;

-- Workspace <-> Knowledge Base (many-to-many)
CREATE TABLE IF NOT EXISTS workspaces.workspace_knowledge_bases (
    workspace_id        UUID NOT NULL,
    knowledge_base_id   UUID NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_workspace_knowledge_bases PRIMARY KEY (workspace_id, knowledge_base_id),
    CONSTRAINT fk_wkb_workspace_id FOREIGN KEY (workspace_id)
        REFERENCES workspaces.workspaces (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_wkb_knowledge_base_id
    ON workspaces.workspace_knowledge_bases (knowledge_base_id);

COMMENT ON TABLE workspaces.workspace_knowledge_bases
    IS 'Links workspaces to knowledge base resources for RAG retrieval.';

-- MOB <-> MCP Server (many-to-many, references governance catalog)
CREATE TABLE IF NOT EXISTS mobs.mob_mcp_servers (
    mob_id          UUID NOT NULL,
    catalog_id      UUID NOT NULL,
    resource_name   VARCHAR(256) NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_mob_mcp_servers PRIMARY KEY (mob_id, catalog_id),
    CONSTRAINT fk_mob_mcp_mob_id FOREIGN KEY (mob_id)
        REFERENCES mobs.mobs (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_mob_mcp_catalog_id
    ON mobs.mob_mcp_servers (catalog_id);

COMMENT ON TABLE mobs.mob_mcp_servers
    IS 'Links MOBs to MCP server resources from the authorized catalog.';

COMMIT;
