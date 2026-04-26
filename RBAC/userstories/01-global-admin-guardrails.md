# Global Admin — Guardrails & Safety

## GA-GR-001: Configure Global Mandatory Guardrails

**Priority:** P0
**As a** Global Admin,
**I want to** create and configure global guardrails backed by Amazon Bedrock,
**So that** all AI systems across the enterprise are subject to mandatory safety constraints regardless of department or user configuration.

### Acceptance Criteria
- [ ] Global Admin can create guardrail configurations with input, output, and behavioral scope types
- [ ] Guardrails marked as `is_mandatory: true` are automatically applied to every MOB and Agent across all departments
- [ ] Mandatory guardrails cannot be overridden or disabled by Department Admins or Normal Users
- [ ] Guardrail rules are stored as structured JSONB and support content filters, topic restrictions, and word/phrase blocklists
- [ ] Integration with Amazon Bedrock Guardrails API is functional for runtime enforcement
- [ ] Changes to mandatory guardrails take effect on all active AI systems within 5 minutes

### Technical Notes
- Maps to `guardrails.guardrail_config` table with `owner_type = 'organization'` and `is_mandatory = true`
- Enforcement layer must intercept all Agent I/O via the `POST /evaluation/check` endpoint
- Bedrock guardrail ID stored in guardrail config for runtime evaluation

---

## GA-GR-002: View and Manage Global Guardrail Templates

**Priority:** P1
**As a** Global Admin,
**I want to** create, edit, and manage reusable guardrail templates,
**So that** I can standardize safety configurations across departments and enable Department Admins to apply consistent rules.

### Acceptance Criteria
- [ ] Global Admin can create guardrail templates with input_rules, output_rules, and behavioral_rules
- [ ] Templates are versioned; updating a template creates a new version
- [ ] Templates show a reference count of how many guardrail instances use them
- [ ] Global Admin can deprecate (but not delete) templates that are in active use
- [ ] Department Admins can browse and instantiate global templates for their department

### Technical Notes
- Maps to `guardrails.guardrail_template` table
- `reference_count` tracks active usage

---

## GA-GR-003: Monitor Guardrail Violations Enterprise-Wide

**Priority:** P0
**As a** Global Admin,
**I want to** view all guardrail violations across the entire platform with filtering and drill-down capability,
**So that** I can identify compliance risks, repeat offenders, and systemic safety gaps.

### Acceptance Criteria
- [ ] Dashboard shows violation count by department, severity, scope type, and time range
- [ ] Violations are filterable by department, user, agent, guardrail, and date range
- [ ] Each violation record shows the triggering agent, guardrail rule, violation detail, and timestamp
- [ ] Global Admin can export violation reports as CSV
- [ ] Violations flagged as critical trigger real-time notifications to the Global Admin

### Technical Notes
- Maps to `guardrails.guardrail_violation` table joined with `agents.agent` and `identity.user`
- Notification via `observability.notification` system

---

## GA-GR-004: Enforce Guardrail Compliance Scoring

**Priority:** P1
**As a** Global Admin,
**I want to** see guardrail enablement as a factor in each user's compliance score,
**So that** I can identify users and departments that are not adequately applying safety configurations.

### Acceptance Criteria
- [ ] Compliance score includes `guardrail_enablement` metric (0.0 to 1.0)
- [ ] Score penalizes users whose agents or MOBs lack guardrail bindings
- [ ] Score penalizes users with high violation counts
- [ ] Compliance label automatically assigned: excellent / good / needs_improvement / high_risk
- [ ] Global Admin can set threshold values for each compliance label

### Technical Notes
- Maps to `governance.compliance_score` table
- Recalculated periodically or on-demand via security scan

---

## GA-GR-005: Block Deployment of Unguarded Systems

**Priority:** P0
**As a** Global Admin,
**I want to** enforce a policy that prevents deployment of AI systems that do not have all mandatory guardrails applied,
**So that** no production system can bypass enterprise safety requirements.

### Acceptance Criteria
- [ ] Deployment pipeline checks for mandatory guardrail bindings before `POST /deployments/build`
- [ ] If any mandatory guardrail is missing, deployment is blocked with a clear error message
- [ ] The workspace readiness check (`GET /workspaces/{ws_id}/readiness`) includes guardrail compliance status
- [ ] Global Admin can temporarily waive this requirement for specific workspaces with an expiry date and audit trail
- [ ] Waiver grants are logged in the audit system
