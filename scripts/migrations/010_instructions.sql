-- Migration 010: Add instructions columns to MOBs and Data Sources
BEGIN;
ALTER TABLE mobs.mobs ADD COLUMN IF NOT EXISTS instructions TEXT NOT NULL DEFAULT '';
COMMENT ON COLUMN mobs.mobs.instructions IS 'Behavioral instructions for MOB orchestration — how agents should collaborate, pass data, handle errors.';

ALTER TABLE data_sources.data_sources ADD COLUMN IF NOT EXISTS instructions TEXT NOT NULL DEFAULT '';
COMMENT ON COLUMN data_sources.data_sources.instructions IS 'Usage instructions for the data source — constraints, access patterns, PII handling.';
COMMIT;
