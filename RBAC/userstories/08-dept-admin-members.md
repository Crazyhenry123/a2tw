# Department Admin — Member Management

## DA-MM-001: View Department Members

**Priority:** P0
**As a** Department Admin,
**I want to** view all users in my department with their roles, status, and activity summary,
**So that** I can manage my team's access and identify any issues.

### Acceptance Criteria
- [ ] Department Admin sees only users in their own department via `GET /admin/users?department={dept}`
- [ ] List shows: name, email, role, status, last login, quota usage summary, compliance label
- [ ] Filterable by role, status, and search term
- [ ] Sortable by any displayed field
- [ ] Department Admin cannot see users from other departments

### Technical Notes
- API scoping: Department Admin requests are automatically filtered to their department

---

## DA-MM-002: Temporarily Suspend Members (48-Hour Max)

**Priority:** P0
**As a** Department Admin,
**I want to** temporarily suspend department members for up to 48 hours,
**So that** I can quickly respond to minor policy violations or security concerns at the department level without needing Global Admin intervention.

### Acceptance Criteria
- [ ] Department Admin can suspend a member with a mandatory expiry time (max 48 hours from now)
- [ ] Suspension reason is required and stored
- [ ] Suspended member's active sessions are invalidated
- [ ] Suspended member's running AI systems are paused
- [ ] After the expiry time, the user is automatically reactivated
- [ ] Department Admin can manually lift the suspension before expiry
- [ ] Department Admin CANNOT suspend other Department Admins or Global Admins
- [ ] If a longer suspension is needed, Department Admin must escalate to Global Admin

### Technical Notes
- Requires a new field: `suspension_expires_at` on `identity.user` or a separate suspension record
- Background job to auto-reactivate expired suspensions

---

## DA-MM-003: View Member Resource Usage

**Priority:** P1
**As a** Department Admin,
**I want to** view detailed resource usage for each member in my department,
**So that** I can identify heavy users, underutilized quotas, and optimize resource allocation.

### Acceptance Criteria
- [ ] For each member: current count of workspaces, agents, MOBs, deployed systems
- [ ] Token usage: current period consumption vs. individual quota
- [ ] Storage usage: current vs. quota
- [ ] Comparison view across department members
- [ ] Ability to drill down into a member's specific resources

---

## DA-MM-004: Assign Roles Within Department

**Priority:** P1
**As a** Department Admin,
**I want to** assign roles to members within my department (user or readonly only),
**So that** I can manage access levels for my team without Global Admin involvement.

### Acceptance Criteria
- [ ] Department Admin can assign role level 2 (user) or level 3 (readonly) to department members
- [ ] Department Admin CANNOT assign role level 0 (superadmin) or level 1 (dept_admin)
- [ ] Role changes are immediate and audit-logged
- [ ] Department Admin can see the current role of each member

---

## DA-MM-005: Escalate Member Issues to Global Admin

**Priority:** P2
**As a** Department Admin,
**I want to** escalate member issues (e.g., requesting permanent suspension, role elevation, quota exceptions) to the Global Admin,
**So that** actions beyond my authority can be handled through a formal process.

### Acceptance Criteria
- [ ] Department Admin can create an escalation request with type, target user, justification
- [ ] Escalation types: permanent_suspension, role_elevation, quota_exception, security_concern
- [ ] Global Admin receives the escalation as a task/notification
- [ ] Escalation status is trackable: pending / in_progress / resolved / declined
- [ ] Resolution notes are visible to the Department Admin
