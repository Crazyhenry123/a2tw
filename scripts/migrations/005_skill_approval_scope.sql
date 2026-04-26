-- Migration 005: Add approval_scope to skill_approvals
-- Phase 10: Two-tier skill approval (department vs platform)

BEGIN;

ALTER TABLE skills.skill_approvals ADD COLUMN IF NOT EXISTS approval_scope VARCHAR(20) NOT NULL DEFAULT 'platform';
ALTER TABLE skills.skill_approvals ADD COLUMN IF NOT EXISTS approved_for_department VARCHAR(200);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_approval_scope'
    ) THEN
        ALTER TABLE skills.skill_approvals ADD CONSTRAINT chk_approval_scope
            CHECK (approval_scope IN ('department', 'platform'));
    END IF;
END $$;

COMMIT;
