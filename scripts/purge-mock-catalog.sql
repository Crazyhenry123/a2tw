-- =============================================================================
-- Agent2TheWorld — Purge Mock Resource-Catalog Data
-- Removes the 47 seeded catalog entries (d0000000-...-0060-* ids) + their
-- department-assignment rows. Leaves users, departments, skills, MCPs,
-- workspaces, MOBs, and agents intact so logins keep working.
-- =============================================================================
BEGIN;

-- 1. Department selections reference the catalog entries by resource_type +
--    resource_id. Delete selections that point at seeded skill/mcp/model rows.
DELETE FROM governance.department_resource_selections
 WHERE resource_id::text LIKE 'd0000000-0000-0000-0010-%'   -- seeded skill ids
    OR resource_id::text LIKE 'd0000000-0000-0000-0020-%'   -- seeded mcp ids
    OR resource_id::text LIKE 'd0000000-0000-0000-0030-%';  -- seeded model ids

-- 2. The authorized_resources rows themselves.
DELETE FROM governance.authorized_resources
 WHERE id::text LIKE 'd0000000-0000-0000-0060-%';

COMMIT;

-- Verify
SELECT 'authorized_resources remaining' AS check, COUNT(*) FROM governance.authorized_resources;
SELECT 'department_resource_selections remaining', COUNT(*) FROM governance.department_resource_selections;
SELECT 'skills remaining (expected: unchanged)', COUNT(*) FROM skills.skills;
