# Global Admin — Quota Management

## GA-QM-001: Create and Manage Quota Templates

**Priority:** P0
**As a** Global Admin,
**I want to** create and manage quota templates that define resource limits,
**So that** I can standardize resource allocation across roles and departments.

### Acceptance Criteria
- [ ] Global Admin can create quota templates via `POST /admin/quotas`
- [ ] Template fields: max_workspaces, max_agents, max_mobs_per_workspace, max_deployed_systems, monthly_token_limit, storage_limit_bytes
- [ ] Templates can be named and associated with roles (e.g., "Standard User Quota", "Power User Quota")
- [ ] Editing a template updates limits for all users assigned to that template going forward
- [ ] Existing usage that exceeds a lowered quota is not forcibly removed but prevents new resource creation

### Technical Notes
- Maps to `identity.quota_template` table linked to `identity.role`

---

## GA-QM-002: Set Department-Level Quotas

**Priority:** P0
**As a** Global Admin,
**I want to** set resource quotas at the department level,
**So that** each department has a bounded allocation of platform resources that cannot be exceeded by the sum of its members.

### Acceptance Criteria
- [ ] Global Admin can set department-level throttles: max_agents, max_mobs, max_workspaces, monthly_token_limit
- [ ] Department-level quotas are the hard ceiling — the sum of all member quotas within a department cannot exceed the department quota
- [ ] When a department approaches its quota (80%), Department Admins receive a warning notification
- [ ] When a department hits its quota, new resource creation by any member is blocked
- [ ] Department quota dashboard shows current usage vs. limit for each resource type

### Technical Notes
- Maps to `governance.department_throttles` table
- Enforcement at API layer: check department aggregate before allowing resource creation

---

## GA-QM-003: Set Memory Quotas per Department

**Priority:** P1
**As a** Global Admin,
**I want to** set memory storage quotas per department for Expert Agent memory,
**So that** persistent memory consumption is controlled and costs are bounded.

### Acceptance Criteria
- [ ] Global Admin can set `global_memory_limit_bytes` and `workspace_memory_limit_bytes` per department
- [ ] Memory quota enforcement prevents new memory storage when limit is reached
- [ ] Dashboard shows memory usage per department and workspace
- [ ] Users receive a warning when approaching memory limits

### Technical Notes
- Maps to `generator.memory_quota` table

---

## GA-QM-004: View Quota Usage Dashboard

**Priority:** P1
**As a** Global Admin,
**I want to** view a platform-wide dashboard showing quota usage across all departments and users,
**So that** I can identify departments or users nearing their limits and proactively adjust quotas.

### Acceptance Criteria
- [ ] Dashboard shows per-department: current usage / quota for each resource type
- [ ] Dashboard shows per-user breakdown within each department
- [ ] Color-coded indicators: green (<60%), yellow (60-80%), orange (80-95%), red (>95%)
- [ ] Historical usage trends visualized over time
- [ ] Export capability for quota reports

### Technical Notes
- Aggregates from `identity.quota_usage` table grouped by department

---

## GA-QM-005: Configure Quota Alerts

**Priority:** P2
**As a** Global Admin,
**I want to** configure alert thresholds for quota usage,
**So that** relevant admins are automatically notified before quotas are exhausted.

### Acceptance Criteria
- [ ] Configurable alert thresholds per resource type (e.g., notify at 70%, 90%, 100%)
- [ ] Alerts sent to: the affected user, their Department Admin, and Global Admin
- [ ] Alert delivery via in-app notification and optional webhook
- [ ] Alert history is viewable and searchable
