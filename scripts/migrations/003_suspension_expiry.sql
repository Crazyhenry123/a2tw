-- Migration 003: Add suspension expiry fields to identity.users
-- Phase 8: Time-limited suspension with auto-reactivation

BEGIN;

ALTER TABLE identity.users ADD COLUMN IF NOT EXISTS suspended_by UUID;
ALTER TABLE identity.users ADD COLUMN IF NOT EXISTS suspended_at TIMESTAMPTZ;
ALTER TABLE identity.users ADD COLUMN IF NOT EXISTS suspension_expires_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_users_suspension_expires
    ON identity.users(suspension_expires_at)
    WHERE status = 'suspended' AND suspension_expires_at IS NOT NULL;

COMMIT;
