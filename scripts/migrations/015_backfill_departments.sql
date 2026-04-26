-- Migration 015: Backfill identity.departments from user department strings.
--
-- Migration 004 created the departments table and populated it from the users
-- that existed at that moment. On fresh deploys this runs against an empty
-- users table and 004's backfill is a no-op; later seed data inserts users
-- with department *strings* but never populates the entity table. The admin
-- /api/v1/admin/departments endpoint then returns [] and the resource-
-- catalog admin UI can't select a department to assign resources to.
--
-- Re-runs the 004 backfill after any seed data is loaded. Idempotent via
-- ON CONFLICT on the unique department name.

BEGIN;

INSERT INTO identity.departments (name)
SELECT DISTINCT department FROM identity.users
WHERE department IS NOT NULL AND department != ''
ON CONFLICT (name) DO NOTHING;

UPDATE identity.users u
SET department_id = d.id
FROM identity.departments d
WHERE u.department = d.name AND u.department_id IS NULL;

COMMIT;
