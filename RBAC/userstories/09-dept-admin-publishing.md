# Department Admin — Publishing & Approval

## DA-PA-001: Build and Publish Department Tools

**Priority:** P0
**As a** Department Admin,
**I want to** build custom tools and publish them to department members,
**So that** my department has access to specialized capabilities tailored to our workflows.

### Acceptance Criteria
- [ ] Department Admin can create skills with `source: organization` and `owner_id` set to department
- [ ] Tools go through a local review before publishing to members
- [ ] Published tools appear in department members' available skill list
- [ ] Department Admin can unpublish (delist) tools that are no longer needed
- [ ] Delisted tools are removed from the skill marketplace but existing bindings continue to function

### Technical Notes
- Skills with `source: organization` are department-scoped
- Status flow for department tools: draft → published → delisted

---

## DA-PA-002: Build and Publish Department Knowledge Bases

**Priority:** P0
**As a** Department Admin,
**I want to** create, curate, and publish knowledge bases that are specific to my department's domain,
**So that** members can leverage shared domain knowledge in their AI systems.

### Acceptance Criteria
- [ ] Department Admin can create KBs from S3, manual upload, or Bedrock KB sources
- [ ] KBs can be tagged with categories for discoverability
- [ ] Publishing makes the KB available to all department members
- [ ] Department Admin can update/re-index published KBs
- [ ] Members are notified when a new KB is published

---

## DA-PA-003: Build and Publish Department Guardrails

**Priority:** P1
**As a** Department Admin,
**I want to** create and publish department-level guardrail configurations,
**So that** members have access to pre-built safety templates appropriate for our department's use cases.

### Acceptance Criteria
- [ ] Department Admin can create guardrail templates with input/output/behavioral rules
- [ ] Templates can be marked as recommended or mandatory for the department
- [ ] Mandatory department guardrails are automatically applied to all new agent/MOB configurations
- [ ] Members can browse and apply optional department guardrail templates
- [ ] Department guardrails never override global mandatory guardrails

---

## DA-PA-004: Build and Publish Department Harness Templates

**Priority:** P1
**As a** Department Admin,
**I want to** create and publish reusable harness configurations (agent and MOB level),
**So that** members can quickly apply standardized safety boundaries to their AI systems.

### Acceptance Criteria
- [ ] Department Admin can create agent harness templates (input_spec, output_spec, tool_failure, timeout, boundaries)
- [ ] Department Admin can create MOB harness templates (output_validation_rules, retry_strategy, human_review_trigger, max_consecutive_errors)
- [ ] Templates are publishable to department members
- [ ] Members can apply a template to their agent/MOB configuration in one click
- [ ] Department Admin can mandate minimum harness configurations (e.g., all agents must have a timeout set)

---

## DA-PA-005: Approve Member-Submitted Skills

**Priority:** P0
**As a** Department Admin,
**I want to** review and approve skills submitted by department members before they are published,
**So that** I can ensure quality, safety, and relevance of member-created skills.

### Acceptance Criteria
- [ ] Skills submitted by department members with `status: pending_approval` appear in the Department Admin's review queue
- [ ] Review view shows: skill definition, version, schemas, test cases, security scan
- [ ] Department Admin can approve (for department use) or reject with comments
- [ ] Department-approved skills are published within the department scope only
- [ ] For platform-wide publishing, skill must also be approved by Global Admin
- [ ] Approval decisions are audit-logged

### Technical Notes
- Two-tier approval: Department Admin approves for department use → Global Admin approves for platform-wide marketplace

---

## DA-PA-006: Manage Department Agent Templates

**Priority:** P2
**As a** Department Admin,
**I want to** create and publish agent templates tailored to my department's common use cases,
**So that** members can quickly spin up agents with pre-configured roles, skills, and system prompts.

### Acceptance Criteria
- [ ] Department Admin can create agent templates with: role_type, default_system_prompt, recommended_skill_ids, default_harness
- [ ] Templates are publishable to department members
- [ ] Members see department templates alongside system templates when creating agents
- [ ] Template usage tracking shows which templates are most popular
