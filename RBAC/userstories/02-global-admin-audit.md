# Global Admin — Audit & SIEM

## GA-AU-001: Access Enterprise-Wide Audit Logs

**Priority:** P0
**As a** Global Admin,
**I want to** view all audit events across the entire platform with the highest privilege level,
**So that** I have complete visibility into every action taken by any user, admin, or automated process.

### Acceptance Criteria
- [ ] Global Admin can query all audit events via `GET /audit/events` without department-scoping restrictions
- [ ] Audit events include: actor (user_id, role), action, resource_type, resource_id, timestamp, IP address, and outcome (success/failure)
- [ ] Supports filtering by user, department, action type, resource type, date range, and outcome
- [ ] Supports pagination with cursor-based navigation for large result sets
- [ ] Audit logs are immutable — no user (including Global Admin) can delete or modify audit entries
- [ ] Logs are retained for a configurable period (minimum 1 year)

### Technical Notes
- Stored in `governance` schema audit tables
- Immutability enforced at database level (no UPDATE/DELETE grants on audit tables)

---

## GA-AU-002: Receive SIEM Findings and Alerts

**Priority:** P0
**As a** Global Admin,
**I want to** receive automated findings and alerts from the SIEM system based on audit log analysis,
**So that** I am proactively notified of security threats, anomalous behavior, and policy violations.

### Acceptance Criteria
- [ ] SIEM integration detects anomalous patterns: unusual login locations, bulk resource deletion, privilege escalation attempts, excessive API calls
- [ ] Findings are classified by severity: critical, high, medium, low
- [ ] Critical findings generate immediate notifications (in-app + email/webhook)
- [ ] Findings are stored as `governance.scan_finding` records with full detail
- [ ] Global Admin can acknowledge, resolve, or dismiss findings with comments
- [ ] Finding status transitions are themselves audited

### Technical Notes
- Maps to `governance.scan_finding` with `alert_status` enum: open/acknowledged/resolved/dismissed
- Notification via `observability` service webhook and in-app notification

---

## GA-AU-003: Trigger and View Security Scans

**Priority:** P1
**As a** Global Admin,
**I want to** trigger manual security scans and view scheduled scan results,
**So that** I can proactively assess the security posture of the platform and individual users.

### Acceptance Criteria
- [ ] Global Admin can trigger a full platform scan or a targeted scan (by department or user)
- [ ] Scan results show: total users scanned, total findings by severity (high/medium/low)
- [ ] Each finding links to the specific user, resource, and rule that was violated
- [ ] Scan results are paginated and exportable
- [ ] Scheduled scans run automatically (e.g., weekly) with results stored historically

### Technical Notes
- Maps to `governance.scan_result` and `governance.scan_finding` tables
- `triggered_by` enum: scheduled / manual

---

## GA-AU-004: View User Compliance Scores

**Priority:** P1
**As a** Global Admin,
**I want to** view compliance scores for all users across the enterprise,
**So that** I can identify high-risk users and departments requiring intervention.

### Acceptance Criteria
- [ ] Dashboard displays compliance scores aggregated by department and individual user
- [ ] Score breakdown shows: harness_completeness, guardrail_enablement, credential_compliance, incident_score, remediation_timeliness
- [ ] Users are labeled: excellent / good / needs_improvement / high_risk
- [ ] Global Admin can drill down from department-level to individual user scores
- [ ] Score trends are visualized over time (weekly/monthly)
- [ ] Users with "high_risk" label are highlighted and filterable

### Technical Notes
- Maps to `governance.compliance_score` table
- Score recalculation triggered by scans or on-demand

---

## GA-AU-005: View Cost and Token Usage Analytics

**Priority:** P1
**As a** Global Admin,
**I want to** view cost summaries and token usage breakdowns across all departments and users,
**So that** I can monitor platform spending, detect abuse, and inform quota decisions.

### Acceptance Criteria
- [ ] Cost dashboard shows total spend by department, user, resource type, and time period
- [ ] Token usage dashboard shows consumption against quotas per department and user
- [ ] Alerts can be configured when a department or user exceeds a percentage of their quota (e.g., 80%, 100%)
- [ ] Usage trends are visualized over configurable time windows
- [ ] Export capability for cost and usage reports
