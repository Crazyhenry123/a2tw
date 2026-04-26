-- Migration 006: Add category column to authorized_resources for grouping
-- Run: psql -f scripts/migrations/006_catalog_category.sql

BEGIN;

ALTER TABLE governance.authorized_resources
    ADD COLUMN IF NOT EXISTS category VARCHAR(100);

COMMENT ON COLUMN governance.authorized_resources.category IS 'Functional category for grouping (e.g., development, data, support, communication)';

-- Backfill categories from skills.skills where resource_type = 'skill'
UPDATE governance.authorized_resources ar
SET category = s.category
FROM skills.skills s
WHERE ar.resource_type = 'skill'
  AND ar.resource_id = s.id::text
  AND ar.category IS NULL;

-- Set default categories for non-skill resources
UPDATE governance.authorized_resources
SET category = 'integration'
WHERE resource_type = 'mcp_server' AND category IS NULL;

UPDATE governance.authorized_resources
SET category = 'foundation_model'
WHERE resource_type = 'model' AND category IS NULL;

UPDATE governance.authorized_resources
SET category = 'knowledge'
WHERE resource_type = 'knowledge_base' AND category IS NULL;

COMMIT;
