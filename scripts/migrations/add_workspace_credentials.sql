-- Migration: Add workspaces.workspace_credentials junction table
-- Maps AWS resources/credentials to specific workspaces.

BEGIN;

CREATE TABLE IF NOT EXISTS workspaces.workspace_credentials (
    workspace_id    UUID            NOT NULL,
    resource_name   VARCHAR(256)    NOT NULL,
    resource_type   VARCHAR(100)    NOT NULL,
    added_at        TIMESTAMPTZ     NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_workspace_credentials PRIMARY KEY (workspace_id, resource_name),
    CONSTRAINT fk_workspace_credentials_workspace_id
        FOREIGN KEY (workspace_id) REFERENCES workspaces.workspaces (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_workspace_credentials_workspace_id
    ON workspaces.workspace_credentials (workspace_id);

COMMIT;
