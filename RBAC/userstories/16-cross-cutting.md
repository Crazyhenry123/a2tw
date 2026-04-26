# Cross-Cutting Concerns — All Roles

## CC-001: Role-Based UI Rendering

**Priority:** P0
**As a** user of any role,
**I want to** see only the UI sections and actions that my role permits,
**So that** the interface is clean, uncluttered, and does not expose functionality I cannot use.

### Acceptance Criteria
- [ ] Navigation menu adapts to user's role level
  - Global Admin: sees all admin panels (departments, catalog, users, roles, quotas, audit, compliance, cost, usage)
  - Department Admin: sees department management panels (members, resources, KBs, skills approval, quotas)
  - Normal User: sees workspace, agents, teams, guardrails, credentials, costs, logs, profile
  - Readonly: sees read-only views with all action buttons hidden
- [ ] Action buttons (create, edit, delete, approve) are hidden for unauthorized actions
- [ ] Direct URL access to unauthorized pages returns a 403 page with explanation
- [ ] Role-based rendering is enforced on both frontend (UI hiding) and backend (API authorization)

---

## CC-002: API-Level Permission Enforcement

**Priority:** P0
**As a** system architect,
**I want to** enforce permissions at the API layer for every protected endpoint,
**So that** even if the frontend is bypassed, unauthorized actions are blocked at the server.

### Acceptance Criteria
- [ ] Every API endpoint has a permission requirement defined
- [ ] JWT token includes user's role and permissions
- [ ] Middleware checks: (1) is user authenticated? (2) does user's role have the required permission?
- [ ] Resource ownership is verified: users can only access their own resources (unless admin)
- [ ] Department scoping: Department Admins can only access resources within their department
- [ ] Permission denied responses return 403 with a clear message (no information leakage)
- [ ] All authorization failures are audit-logged

---

## CC-003: Resource Ownership Scoping

**Priority:** P0
**As a** user of any role,
**I want to** be guaranteed that I can only access resources I own or am authorized to view,
**So that** data isolation between users is maintained.

### Acceptance Criteria
- [ ] Normal Users see only their own: workspaces, agents, MOBs, credentials, generation sessions, memories
- [ ] Department Admins see their own resources + can manage department-scoped resources and member data
- [ ] Global Admins can access all resources across the platform
- [ ] List endpoints are automatically filtered by ownership scope based on role
- [ ] Detail endpoints return 404 (not 403) for resources the user doesn't own — preventing enumeration attacks
- [ ] Readonly users can view but cannot modify any resources

---

## CC-004: Audit Trail for All State-Changing Operations

**Priority:** P0
**As a** system architect,
**I want to** ensure every state-changing operation across all roles is recorded in the audit log,
**So that** the platform maintains a complete, tamper-proof record of all actions.

### Acceptance Criteria
- [ ] The following events are audited: resource creation, update, deletion; role changes; status changes; login/logout; approval decisions; deployment triggers; guardrail violations; quota changes; suspension/reactivation
- [ ] Audit record includes: actor_id, actor_role, action, resource_type, resource_id, timestamp, IP address, before_state, after_state, outcome
- [ ] Audit records are immutable (append-only)
- [ ] Audit retention follows configurable policy (minimum 1 year)
- [ ] Audit system is resilient — action proceeds even if audit write temporarily fails (with compensating write later)

---

## CC-005: Session Management and Authentication

**Priority:** P0
**As a** user of any role,
**I want to** authenticate securely and have my session managed reliably,
**So that** my account is protected and I can work without unexpected interruptions.

### Acceptance Criteria
- [ ] Authentication via AWS Cognito with SSO support
- [ ] Session tokens stored in Redis with configurable expiry
- [ ] Suspended users' sessions are immediately invalidated
- [ ] Session refresh before expiry to prevent mid-work interruptions
- [ ] Logout invalidates the session server-side
- [ ] Concurrent session limit configurable per role (e.g., max 3 active sessions)
- [ ] Session activity is logged (login, logout, refresh, forced termination)

### Technical Notes
- Maps to identity service auth endpoints and Redis session store

---

## CC-006: Graceful Quota Enforcement

**Priority:** P1
**As a** user of any role,
**I want to** receive clear feedback when I approach or hit resource quotas,
**So that** I understand my limits and can take action (request increase, clean up resources, or optimize usage).

### Acceptance Criteria
- [ ] Warning indicators appear when any resource type is at 80%+ of quota
- [ ] Quota exceeded errors return HTTP 429 with a clear message: which quota, current usage, limit, and suggested actions
- [ ] Quota information is visible in the user profile/dashboard
- [ ] Quota enforcement is real-time (not eventual) — checked at the point of resource creation
- [ ] Existing resources are never forcibly removed when quotas are lowered — only new creation is blocked
- [ ] Users can see a breakdown of their quota usage by resource type
