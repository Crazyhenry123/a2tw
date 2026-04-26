-- Migration 017: Hardening for deployments.deployment_packages.
-- Adds foreign keys, a covering composite index for the list query path,
-- a reverse-lookup index, and a size CHECK on the manifest JSONB. Shrinks
-- s3_prefix from VARCHAR(512) → VARCHAR(128). Idempotent.

BEGIN;

-- 1. Foreign keys (skipped if already present)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_packages_workspace'
    ) THEN
        ALTER TABLE deployments.deployment_packages
            ADD CONSTRAINT fk_packages_workspace
            FOREIGN KEY (workspace_id) REFERENCES workspaces.workspaces(id)
            ON DELETE CASCADE;
    END IF;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_packages_proposal'
    ) THEN
        ALTER TABLE deployments.deployment_packages
            ADD CONSTRAINT fk_packages_proposal
            FOREIGN KEY (proposal_id) REFERENCES generator.system_proposals(id)
            ON DELETE RESTRICT;
    END IF;
END $$;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_packages_deployment'
    ) THEN
        ALTER TABLE deployments.deployment_packages
            ADD CONSTRAINT fk_packages_deployment
            FOREIGN KEY (deployment_id) REFERENCES deployments.deployments(id)
            ON DELETE SET NULL;
    END IF;
END $$;

-- 2. Composite covering index for the workspace list query
CREATE INDEX IF NOT EXISTS idx_packages_workspace_built_desc
    ON deployments.deployment_packages(workspace_id, built_at DESC);

-- 3. Partial index on deployment_id for reverse lookup (most rows are NULL)
CREATE INDEX IF NOT EXISTS idx_packages_deployment_id
    ON deployments.deployment_packages(deployment_id)
    WHERE deployment_id IS NOT NULL;

-- 4. Cap manifest size at 1 MiB to prevent pathological JSONB blowups
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_packages_manifest_size'
    ) THEN
        ALTER TABLE deployments.deployment_packages
            ADD CONSTRAINT chk_packages_manifest_size
            CHECK (pg_column_size(manifest) < 1048576);
    END IF;
END $$;

-- 5. Shrink s3_prefix — actual format is `packages/{UUID}/` (~45 chars).
-- 128 is plenty of headroom and avoids wasted catalog metadata.
ALTER TABLE deployments.deployment_packages
    ALTER COLUMN s3_prefix TYPE VARCHAR(128);

COMMIT;
