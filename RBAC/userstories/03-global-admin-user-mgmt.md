# Global Admin — User Management

## GA-UM-001: Suspend Any User Globally

**Priority:** P0
**As a** Global Admin,
**I want to** suspend any user account across the platform immediately,
**So that** I can respond to security incidents, policy violations, or compliance breaches by revoking access without delay.

### Acceptance Criteria
- [ ] Global Admin can change any user's status to `suspended` via `PATCH /admin/users/{user_id}/status`
- [ ] Suspension is immediate — the user's active sessions are invalidated
- [ ] All AI systems owned by the suspended user are paused (agents set to `disabled`, MOBs to `error`)
- [ ] Suspended users cannot authenticate or call any API endpoints
- [ ] Suspension action is recorded in the audit log with reason and timestamp
- [ ] No time limit on Global Admin suspension (unlike Department Admin's 48h limit)

### Technical Notes
- Maps to `identity.user.status` enum: active/suspended/deactivated
- Session invalidation requires Redis session store clear

---

## GA-UM-002: Reactivate Suspended or Deactivated Users

**Priority:** P0
**As a** Global Admin,
**I want to** reactivate suspended or deactivated user accounts,
**So that** I can restore access after an incident is resolved or a user returns.

### Acceptance Criteria
- [ ] Global Admin can change user status from `suspended` to `active` or from `deactivated` to `active`
- [ ] Reactivation restores the user's role and quota assignments
- [ ] Previously paused AI systems are NOT automatically restarted (user must manually re-enable)
- [ ] Reactivation is logged in the audit system

---

## GA-UM-003: Deactivate Users Permanently

**Priority:** P1
**As a** Global Admin,
**I want to** permanently deactivate user accounts (e.g., when an employee leaves),
**So that** abandoned accounts do not pose a security risk and their resources are properly handled.

### Acceptance Criteria
- [ ] Global Admin can set user status to `deactivated`
- [ ] Deactivated user's active sessions are invalidated
- [ ] All running AI systems owned by the user are stopped
- [ ] Deactivated users cannot be restored by Department Admins
- [ ] User data is retained per data retention policy but access is fully revoked
- [ ] Resources (workspaces, agents, MOBs) are flagged as orphaned for admin review

---

## GA-UM-004: Assign Department Admin Role

**Priority:** P0
**As a** Global Admin,
**I want to** be the only role capable of assigning the Department Admin role to users,
**So that** department-level administrative access is strictly controlled and cannot be self-assigned or granted by lower roles.

### Acceptance Criteria
- [ ] Only users with role level 0 (Global Admin) can assign role level 1 (Department Admin) via `PATCH /admin/users/{user_id}/role`
- [ ] Department Admins cannot assign the Department Admin role to others
- [ ] The API enforces: assigning a role requires the assigner's level to be strictly less than the target role's level
- [ ] Role assignment is logged with the assigner's identity, the target user, old role, and new role
- [ ] A user can only be Department Admin for one department at a time

### Technical Notes
- Enforcement in the identity service role-assignment middleware
- Level check: `current_user.role.level < target_role.level` — WRONG, should be `current_user.role.level < target_role.level` for strict hierarchy. Actually: level 0 can assign level 1, but level 1 cannot assign level 1.

---

## GA-UM-005: View and Search All Users

**Priority:** P0
**As a** Global Admin,
**I want to** view and search all user accounts across the platform,
**So that** I can manage the user base, verify role assignments, and investigate specific accounts.

### Acceptance Criteria
- [ ] Global Admin sees all users regardless of department via `GET /admin/users`
- [ ] Filterable by: department, role, status (active/suspended/deactivated), search term (name/email)
- [ ] User list shows: name, email, department, role, status, last login, compliance label
- [ ] Supports pagination and sorting by any displayed field
- [ ] Click-through to detailed user profile showing quota usage and compliance score

---

## GA-UM-006: Bulk User Operations

**Priority:** P2
**As a** Global Admin,
**I want to** perform bulk operations on user accounts (e.g., bulk suspend, bulk role change),
**So that** I can efficiently manage large-scale organizational changes without updating users one by one.

### Acceptance Criteria
- [ ] Global Admin can select multiple users and apply a status change (suspend/activate/deactivate)
- [ ] Global Admin can select multiple users and assign a common role
- [ ] Bulk operations require confirmation with a summary of affected users
- [ ] Each individual change within a bulk operation is separately audit-logged
- [ ] Bulk operations are atomic — if any single operation fails, the entire batch rolls back
