-- Migration 014: Add source_metadata JSONB to governance.authorized_resources
-- Purpose: catalog-imported tools need to carry endpoint_config (URL, auth,
-- method, headers) so they are callable once bound to an agent. Previously
-- the marketplace UNION returned NULL::jsonb for endpoint_config from this
-- source, making catalog tools un-callable.
--
-- Also used by skills/MCPs to record registry-specific metadata so clients
-- can render source-aware detail drawers.

BEGIN;

ALTER TABLE governance.authorized_resources
    ADD COLUMN IF NOT EXISTS source_metadata JSONB NOT NULL DEFAULT '{}'::jsonb;

COMMENT ON COLUMN governance.authorized_resources.source_metadata IS
    'Registry-specific metadata. For tools: endpoint_config { url, method, headers, auth_type }. For others: source-specific fields.';

CREATE INDEX IF NOT EXISTS idx_authorized_resources_source_metadata
    ON governance.authorized_resources USING GIN (source_metadata);

COMMIT;
