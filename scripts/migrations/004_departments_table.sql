-- Migration 004: Create identity.departments table and add FK to users
-- Phase 9: Departments as proper entity with referential integrity
--
-- Strategy: additive migration. Old VARCHAR department column is kept
-- for backward compatibility. A follow-up migration will enforce NOT NULL
-- on department_id and drop the old column.

BEGIN;

-- 1. Create departments table
CREATE TABLE IF NOT EXISTS identity.departments (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name        VARCHAR(200) NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_departments_name UNIQUE (name),
    CONSTRAINT chk_departments_name_len CHECK (char_length(name) >= 1 AND char_length(name) <= 200)
);

CREATE TRIGGER trg_departments_updated_at
    BEFORE UPDATE ON identity.departments
    FOR EACH ROW EXECUTE FUNCTION identity.set_updated_at();

-- 2. Populate from existing department strings
INSERT INTO identity.departments (name)
SELECT DISTINCT department FROM identity.users
WHERE department IS NOT NULL AND department != ''
ON CONFLICT (name) DO NOTHING;

-- 3. Add department_id column to users
ALTER TABLE identity.users ADD COLUMN IF NOT EXISTS department_id UUID;

-- 4. Backfill department_id from department name
UPDATE identity.users u
SET department_id = d.id
FROM identity.departments d
WHERE u.department = d.name;

-- 5. Add FK (nullable for now)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'fk_users_department_id'
    ) THEN
        ALTER TABLE identity.users
        ADD CONSTRAINT fk_users_department_id
            FOREIGN KEY (department_id) REFERENCES identity.departments(id)
            ON DELETE RESTRICT;
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_users_department_id ON identity.users(department_id);

COMMIT;
