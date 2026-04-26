# Normal User — Logs, Metrics & Observability

## NU-OB-001: View Workspace Metrics Dashboard

**Priority:** P0
**As a** Normal User,
**I want to** view metrics and health indicators for my workspaces and deployed AI systems,
**So that** I can monitor performance, identify issues, and understand usage patterns.

### Acceptance Criteria
- [ ] Dashboard shows per-workspace: active agents, active MOBs, request count, error rate, average latency
- [ ] Metrics are scoped to only the user's own workspaces
- [ ] Real-time refresh with configurable time window (last 1h, 6h, 24h, 7d)
- [ ] Drill-down from workspace to individual MOB and agent metrics
- [ ] Key metrics visualized as time-series charts

### Technical Notes
- Maps to `GET /metrics/dashboard` and `GET /metrics/{workspace_id}` endpoints
- Scoped by user_id from JWT

---

## NU-OB-002: View Activity Logs

**Priority:** P0
**As a** Normal User,
**I want to** view activity logs for my own workspaces and AI systems,
**So that** I can debug issues, track agent behavior, and audit actions.

### Acceptance Criteria
- [ ] User can view logs for their own resources only (workspaces, agents, MOBs)
- [ ] Logs include: timestamp, source (agent/MOB/system), level (debug/info/warn/error), message, context
- [ ] Filterable by workspace, agent, MOB, log level, and date range
- [ ] Searchable by keyword in log messages
- [ ] User CANNOT see logs from other users' workspaces or system-level admin logs

### Technical Notes
- Log access scoped by workspace ownership

---

## NU-OB-003: View Cost and Token Usage

**Priority:** P1
**As a** Normal User,
**I want to** view my own cost and token usage breakdown,
**So that** I can understand my consumption, optimize costs, and stay within my quotas.

### Acceptance Criteria
- [ ] Usage dashboard shows: total tokens used this period vs. quota, storage used vs. quota
- [ ] Breakdown by: workspace, agent, model, time period
- [ ] Visual indicator of quota consumption percentage
- [ ] Warning displayed when approaching quota limits (>80%)
- [ ] Historical usage trends across billing periods

### Technical Notes
- Maps to `GET /cost/summary`, `GET /cost/breakdown`, `GET /usage/dashboard`

---

## NU-OB-004: Receive and Manage Notifications

**Priority:** P1
**As a** Normal User,
**I want to** receive and manage notifications about my workspaces and AI systems,
**So that** I am informed of important events like deployment completions, agent errors, quota warnings, and guardrail violations.

### Acceptance Criteria
- [ ] Notifications delivered in-app via `GET /notifications`
- [ ] Notification types: deployment_complete, deployment_failed, agent_error, quota_warning, guardrail_violation, system_alert
- [ ] User can mark notifications as read via `PATCH /notifications/{notification_id}`
- [ ] Unread notification count shown in UI header
- [ ] User can configure notification preferences (which types to receive)
- [ ] User only receives notifications about their own resources

---

## NU-OB-005: View Resource Definitions as Markdown

**Priority:** P1
**As a** Normal User,
**I want to** view the definition of my resources (workspaces, agents, MOBs, skills, guardrails) rendered as readable markdown on the UI,
**So that** I can review and share human-readable documentation of my AI system configurations.

### Acceptance Criteria
- [ ] Each resource detail page has a "View as Markdown" toggle or tab
- [ ] Markdown view includes: all configuration fields, relationships, current status, and metadata
- [ ] For workspaces: includes MOB list, agent inventory, guardrail bindings, observability config
- [ ] For agents: includes skill list, harness config, model, system prompt
- [ ] For MOBs: includes member agents, topology, memory/sandbox/harness config, KB bindings
- [ ] Markdown is copy-paste friendly and downloadable as .md file
- [ ] Virtual assistant definitions are also viewable as markdown (agent + skill bindings + harness)
