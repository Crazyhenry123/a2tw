# Department Admin — Department Quota Management

## DA-QM-001: Set Member-Level Quotas Within Department Limits

**Priority:** P0
**As a** Department Admin,
**I want to** allocate resource quotas to individual members within the department's overall quota,
**So that** resources are distributed appropriately and no single member can exhaust the department's allocation.

### Acceptance Criteria
- [ ] Department Admin can set per-member quotas: max_workspaces, max_agents, max_mobs_per_workspace, monthly_token_limit, storage_limit_bytes
- [ ] System validates: sum of all member quotas for each resource type does not exceed department-level quota
- [ ] If validation fails, a clear error shows: "Cannot allocate {X} — department has {Y} remaining of {Z} total"
- [ ] Default member quotas are inherited from the role's quota template but can be overridden
- [ ] Quota changes take effect immediately (new resource creation restricted, existing resources unaffected)
- [ ] Quota allocation changes are audit-logged

### Technical Notes
- Department-level quotas from `governance.department_throttles`
- Member quotas from `identity.quota_template` (overridable per-member via `identity.quota_usage` records)

---

## DA-QM-002: View Department Quota Dashboard

**Priority:** P0
**As a** Department Admin,
**I want to** view a dashboard showing my department's total quota, current usage, and per-member breakdown,
**So that** I can manage resource allocation proactively.

### Acceptance Criteria
- [ ] Dashboard shows department totals: allocated vs. used for each resource type
- [ ] Per-member breakdown: individual quota vs. usage with percentage indicators
- [ ] Color-coded status: green (<60%), yellow (60-80%), orange (80-95%), red (>95%)
- [ ] Unallocated quota pool is clearly shown (department total - sum of member allocations)
- [ ] Historical usage trends per member and department aggregate

---

## DA-QM-003: Receive Quota Threshold Alerts

**Priority:** P1
**As a** Department Admin,
**I want to** receive alerts when members or the department as a whole approach quota limits,
**So that** I can take proactive action before resource exhaustion causes disruption.

### Acceptance Criteria
- [ ] Department Admin receives in-app notification when any member hits 80% of any quota
- [ ] Department Admin receives notification when department aggregate hits 80% of department quota
- [ ] Alerts include: affected user/resource, current usage, quota limit, percentage
- [ ] Department Admin can view alert history

---

## DA-QM-004: Request Quota Increase from Global Admin

**Priority:** P2
**As a** Department Admin,
**I want to** request an increase to my department's quota from the Global Admin,
**So that** my department can grow its AI system usage when business needs demand it.

### Acceptance Criteria
- [ ] Department Admin can submit a quota increase request with: resource type, requested amount, justification
- [ ] Global Admin receives the request as a notification/task
- [ ] Request status is trackable: pending / approved / partially_approved / denied
- [ ] Approved increases are automatically applied to department throttles
- [ ] Request history is maintained for budget planning
