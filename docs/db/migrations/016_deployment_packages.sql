-- =============================================================================
-- Migration 016: Deployment Packages (renumbered from 009 to avoid collision)
-- Purpose: Track versioned, reviewable deployment packages built from confirmed
--          ProposalV2s. Each package is a frozen S3 artifact bundle with a
--          deterministic content hash; signing makes it immutable for deploy.
-- =============================================================================

BEGIN;

CREATE SCHEMA IF NOT EXISTS deployments;

CREATE TABLE IF NOT EXISTS deployments.deployment_packages (
    pkg_id          UUID         PRIMARY KEY,
    workspace_id    UUID         NOT NULL,
    proposal_id     UUID         NOT NULL,
    s3_prefix       VARCHAR(512) NOT NULL,
    content_hash    VARCHAR(128) NOT NULL,
    manifest        JSONB        NOT NULL,
    status          VARCHAR(32)  NOT NULL DEFAULT 'built',
        -- built | signed | deployed | deprecated
    built_at        TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    signed_at       TIMESTAMPTZ,
    signed_by       UUID,
    deployment_id   UUID,        -- linked after deploy

    CONSTRAINT chk_deployment_packages_status
        CHECK (status IN ('built', 'signed', 'deployed', 'deprecated'))
);

COMMENT ON TABLE  deployments.deployment_packages
    IS 'Versioned deployment packages built from confirmed ProposalV2s.';
COMMENT ON COLUMN deployments.deployment_packages.s3_prefix
    IS 's3://bucket/packages/{pkg_id}/ — all files live under this prefix.';
COMMENT ON COLUMN deployments.deployment_packages.content_hash
    IS 'sha256 over the sorted (path, file_checksum) list; stable across re-uploads.';
COMMENT ON COLUMN deployments.deployment_packages.manifest
    IS 'Full manifest.json copy (files, sources, deployment plan).';

CREATE INDEX IF NOT EXISTS idx_packages_workspace
    ON deployments.deployment_packages(workspace_id);
CREATE INDEX IF NOT EXISTS idx_packages_proposal
    ON deployments.deployment_packages(proposal_id);
CREATE INDEX IF NOT EXISTS idx_packages_status
    ON deployments.deployment_packages(status);

COMMIT;
