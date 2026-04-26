# Normal User — Virtual Assistant (Agent) Building

## NU-VA-001: Create and Configure Agents

**Priority:** P0
**As a** Normal User,
**I want to** create virtual assistants (agents) with specific roles and configurations,
**So that** I can build AI capabilities tailored to my business needs.

### Acceptance Criteria
- [ ] User can create an agent with: name, description, role_type (data_analyst/software_engineer/test_engineer/business_analyst/custom), model_id, system_prompt
- [ ] Agent creation is blocked if user has reached their `max_agents` quota
- [ ] Model selection is restricted to authorized models (global + department-selected)
- [ ] User can edit agent configuration (name, description, system_prompt, model_id)
- [ ] User can delete draft or disabled agents
- [ ] Agent status flow: draft → ready → running → disabled (or error)

### Technical Notes
- Maps to `agents.agent` table
- Model authorization check against `governance.authorized_resources` and `governance.department_resource_selections`

---

## NU-VA-002: Bind Skills to Agents

**Priority:** P0
**As a** Normal User,
**I want to** bind authorized skills to my agents,
**So that** my agents have the capabilities needed to perform their designated tasks.

### Acceptance Criteria
- [ ] User can browse available skills: system skills, department-published skills, own skills, marketplace skills
- [ ] User can only bind skills that are: globally authorized AND department-selected AND status = published
- [ ] User can bind multiple skills to a single agent via `PUT /agents/{agent_id}/skills`
- [ ] Skill binding shows: skill name, category, type, security_level, compatibility with agent role_type
- [ ] Incompatible skill bindings produce a warning (not a hard block)
- [ ] User can unbind skills from agents

### Technical Notes
- Maps to `agents.agent_skill_binding` junction table
- Skill availability = intersection of global catalog, department selections, and published status

---

## NU-VA-003: Configure Agent Harness

**Priority:** P1
**As a** Normal User,
**I want to** configure the safety harness for my agents (input/output specs, timeouts, boundaries),
**So that** my agents operate within defined behavioral boundaries.

### Acceptance Criteria
- [ ] User can configure harness via `PUT /agents/{agent_id}/harness`
- [ ] Harness fields: input_spec, output_spec, tool_failure behavior, timeout, boundaries (all JSONB)
- [ ] User can apply a department-published harness template in one click
- [ ] If department has mandated minimum harness settings, those are enforced (user cannot reduce)
- [ ] Harness configuration is validated before saving

### Technical Notes
- Maps to `agents.agent_harness` table

---

## NU-VA-004: Create Agents from Templates

**Priority:** P1
**As a** Normal User,
**I want to** create agents from pre-defined templates (system and department templates),
**So that** I can quickly start with a well-configured agent for common use cases.

### Acceptance Criteria
- [ ] User can browse agent templates: system templates and department-published templates
- [ ] Templates show: role_type, default_system_prompt, recommended skills, default harness
- [ ] Creating from template pre-fills all configuration fields
- [ ] User can customize any field after template application
- [ ] Template usage is tracked for analytics

### Technical Notes
- Maps to `agents.agent_template` table

---

## NU-VA-005: Build and Manage MOBs (Agent Teams)

**Priority:** P0
**As a** Normal User,
**I want to** create MOBs (Multi-Agent Organization Blocks) to orchestrate teams of agents,
**So that** I can build complex multi-agent systems with defined topologies and coordination.

### Acceptance Criteria
- [ ] User can create a MOB with: name, description, target_task, topology_type (serial_pipeline/parallel/supervisor_executor/custom)
- [ ] User can add/remove agents as MOB members with defined roles and execution order
- [ ] User can configure MOB-level settings: memory, sandbox, harness, knowledge base bindings
- [ ] MOB status flow: draft → ready → active → error
- [ ] User can only add their own agents to their MOBs
- [ ] MOB creation respects workspace-level MOB quotas

### Technical Notes
- Maps to `mobs.mob`, `mobs.mob_member`, `mobs.mob_memory_config`, `mobs.mob_sandbox_config`, `mobs.mob_harness`

---

## NU-VA-006: Submit Skills for Approval

**Priority:** P1
**As a** Normal User,
**I want to** create custom skills and submit them for approval,
**So that** I can extend the platform's capabilities and share useful tools with my department.

### Acceptance Criteria
- [ ] User can create skills with type: tool_invocation, knowledge_retrieval, code_execution, composite
- [ ] User must define: input_schema, output_schema, and at least one test case before submission
- [ ] Submitting triggers a security scan; scan results are attached to the approval request
- [ ] Skill goes to Department Admin for department-scope approval
- [ ] User can track approval status: pending / approved / rejected / changes_requested
- [ ] If changes are requested, user can update and resubmit
- [ ] User can use their own draft skills (not yet approved) in their own agents only

### Technical Notes
- Maps to `skills.skill`, `skills.skill_version`, `skills.skill_approval`
