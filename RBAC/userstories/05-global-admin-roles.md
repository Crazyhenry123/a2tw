# Global Admin — Role & Permission Management

## GA-RP-001: Create and Manage Custom Roles

**Priority:** P0
**As a** Global Admin,
**I want to** create, edit, and delete RBAC roles with custom permission sets,
**So that** I can define granular access levels beyond the default four roles to match organizational needs.

### Acceptance Criteria
- [ ] Global Admin can create new roles via `POST /admin/roles` with a name, description, level, and permissions array
- [ ] Role level determines hierarchy: lower number = higher privilege
- [ ] Permissions use the format `resource:action` (e.g., `agents:create`, `skills:approve`, `admin:users:manage`)
- [ ] Wildcard permissions supported: `agents:*` (all agent actions), `*:*` (superadmin)
- [ ] Roles can be edited (name, description, permissions) but level changes require re-validation of all users with that role
- [ ] Roles with assigned users cannot be deleted (must reassign users first)

### Technical Notes
- Maps to `identity.role` table with `permissions` JSONB array
- Predefined roles: superadmin (0), dept_admin (1), user (2), readonly (3)
- Custom roles can be created at any level

---

## GA-RP-002: View Role-Permission Matrix

**Priority:** P1
**As a** Global Admin,
**I want to** view a matrix showing all roles and their assigned permissions,
**So that** I can audit the permission landscape and identify over-permissioned or under-permissioned roles.

### Acceptance Criteria
- [ ] Matrix view shows all roles as columns and all known permissions as rows
- [ ] Cells indicate granted (checkmark) or denied (empty) for each role-permission pair
- [ ] Roles are sorted by level (highest privilege first)
- [ ] Clicking a role opens its detail editor
- [ ] Matrix is exportable as CSV for compliance documentation

---

## GA-RP-003: Enforce Permission Hierarchy

**Priority:** P0
**As a** Global Admin,
**I want to** ensure that roles at a higher level (lower number) always have a superset of permissions of roles at a lower level (higher number),
**So that** the permission hierarchy is logically consistent and there are no privilege inversion bugs.

### Acceptance Criteria
- [ ] System validates on role save: a role at level N must not grant permissions that a role at level N-1 does not also grant
- [ ] Validation warning is shown if a custom role would create a hierarchy inconsistency
- [ ] The `*:*` wildcard implicitly satisfies all permission checks
- [ ] API middleware enforces permissions at every protected endpoint

### Technical Notes
- Permission check in middleware: iterate user's role permissions, check for exact match or wildcard match

---

## GA-RP-004: Assign Roles to Users

**Priority:** P0
**As a** Global Admin,
**I want to** assign any role to any user,
**So that** I can grant appropriate access levels to individuals based on their responsibilities.

### Acceptance Criteria
- [ ] Global Admin can assign any role (including Department Admin) via `PATCH /admin/users/{user_id}/role`
- [ ] Department Admins can only assign roles at their level or below (level >= 2)
- [ ] Role assignment immediately takes effect on the user's next API call (no session refresh required)
- [ ] Downgrading a user's role does not automatically disable their running resources but restricts future actions
- [ ] Role changes are audit-logged with before/after state

---

## GA-RP-005: View Permission Audit Trail

**Priority:** P1
**As a** Global Admin,
**I want to** view a history of all role and permission changes,
**So that** I can investigate when and by whom permission changes were made for compliance and incident response.

### Acceptance Criteria
- [ ] Audit trail shows: role created/modified/deleted, permission added/removed, user role assigned/changed
- [ ] Each entry shows: who made the change, what changed, when, and the before/after state
- [ ] Filterable by date range, actor, and target role/user
- [ ] Retained for the same period as general audit logs
