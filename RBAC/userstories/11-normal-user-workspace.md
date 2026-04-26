# Normal User — Workspace & Work Units

## NU-WS-001: Create and Manage Workspaces

**Priority:** P0
**As a** Normal User,
**I want to** create workspaces to organize my AI system development projects,
**So that** I can logically separate different business scenarios and manage them independently.

### Acceptance Criteria
- [ ] User can create a workspace with name, description, and business_scenario
- [ ] Workspace creation is blocked if user has reached their `max_workspaces` quota
- [ ] User can edit workspace name, description, and business_scenario
- [ ] User can archive a workspace (status: archived) — this pauses all running systems within
- [ ] User can only see and manage their own workspaces (not other users')
- [ ] Workspace count is tracked against quota in `identity.quota_usage`

### Technical Notes
- Maps to `workspaces.workspace` table
- Owner scoping: API filters by `user_id` from JWT

---

## NU-WS-002: Configure Workspace Observability

**Priority:** P1
**As a** Normal User,
**I want to** configure monitoring and alerting for my workspace,
**So that** I can track the performance and health of my AI systems.

### Acceptance Criteria
- [ ] User can enable/disable metrics collection per workspace
- [ ] User can set log level: debug / info / warn / error
- [ ] User can enable/disable distributed tracing
- [ ] User can configure alert rules (e.g., error rate threshold, latency threshold)
- [ ] User can set a webhook URL for external notifications
- [ ] Changes take effect on the workspace's active systems

### Technical Notes
- Maps to `workspaces.workspace_observability_config`

---

## NU-WS-003: Configure Workspace Validation

**Priority:** P1
**As a** Normal User,
**I want to** configure model evaluation and validation rules for my workspace,
**So that** generated AI systems are validated against quality benchmarks before deployment.

### Acceptance Criteria
- [ ] User can set an evaluation model ID (from authorized models)
- [ ] User can define evaluation criteria (JSONB) and validation rules
- [ ] User can upload or reference a benchmark dataset for testing
- [ ] Validation can be set to synchronous or asynchronous mode
- [ ] Validation results are viewable per workspace

### Technical Notes
- Maps to `workspaces.workspace_validation_config`

---

## NU-WS-004: Assign MOBs to Workspaces

**Priority:** P0
**As a** Normal User,
**I want to** assign MOBs (Multi-Agent Organization Blocks) to my workspaces,
**So that** I can compose complex AI systems from teams of agents within a project context.

### Acceptance Criteria
- [ ] User can assign existing MOBs to a workspace
- [ ] User can remove MOBs from a workspace
- [ ] MOB assignment is blocked if workspace has reached `max_mobs_per_workspace` quota
- [ ] A MOB can be assigned to multiple workspaces (reusable)
- [ ] Workspace readiness check includes MOB status validation

### Technical Notes
- Maps to `workspaces.workspace_mob` junction table

---

## NU-WS-005: Configure Workspace Memory

**Priority:** P2
**As a** Normal User,
**I want to** configure cross-MOB shared memory for my workspace,
**So that** agents in different MOBs can share context and knowledge within the same project.

### Acceptance Criteria
- [ ] User can enable/disable workspace-level shared memory
- [ ] User can set max capacity (tokens) within their storage quota
- [ ] User can configure concurrency control: optimistic_locking or version_number
- [ ] Memory usage is tracked against workspace memory quota

### Technical Notes
- Maps to `workspaces.workspace_memory_config`

---

## NU-WS-006: Check Workspace Deployment Readiness

**Priority:** P0
**As a** Normal User,
**I want to** check my workspace's readiness for deployment,
**So that** I can identify and resolve any missing configurations, guardrail gaps, or quota issues before attempting to deploy.

### Acceptance Criteria
- [ ] Readiness check via `GET /workspaces/{ws_id}/readiness` returns a structured report
- [ ] Report includes: MOB status, agent status, skill bindings, guardrail compliance, quota headroom, credential validity
- [ ] Each check item is marked pass/fail/warning with actionable messages
- [ ] Deployment is only allowed when all P0 checks pass
- [ ] Readiness report is viewable in the workspace UI
