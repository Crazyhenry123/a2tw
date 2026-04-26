# Normal User — Resource Access & Self-Service

## NU-RA-001: Access Authorized Resources

**Priority:** P0
**As a** Normal User,
**I want to** access all resources that have been authorized by Global Admin and selected by my Department Admin,
**So that** I can use vetted tools, models, skills, and knowledge bases in my AI systems.

### Acceptance Criteria
- [ ] User's available resource list is the intersection of: globally authorized + department-selected + active status
- [ ] Resources are browsable by type: skills, MCP servers, tools, models, knowledge bases
- [ ] Each resource shows: name, description, category, type, security_level
- [ ] User can search and filter available resources
- [ ] Unauthorized resources are not visible to the user (no "access denied" — simply not shown)
- [ ] Resource availability updates in real-time when Department Admin changes selections

### Technical Notes
- Query joins: `governance.authorized_resources` + `governance.department_resource_selections` filtered by user's department

---

## NU-RA-002: Browse Skill Marketplace

**Priority:** P0
**As a** Normal User,
**I want to** browse the skill marketplace to discover published skills,
**So that** I can find and bind useful capabilities to my agents.

### Acceptance Criteria
- [ ] Marketplace accessible via `GET /skills/marketplace`
- [ ] Shows all published skills the user is authorized to use
- [ ] Filterable by: category, skill_type, security_level, compatible_role_types
- [ ] Searchable by keyword in name and description
- [ ] Each skill shows: version, input/output schema summary, usage count, approval status
- [ ] User can directly bind marketplace skills to their agents

---

## NU-RA-003: Manage Own Credentials

**Priority:** P0
**As a** Normal User,
**I want to** store and manage AWS credentials for my AI system deployments,
**So that** my deployed systems have proper access to cloud resources.

### Acceptance Criteria
- [ ] User can store credentials via `POST /credentials`
- [ ] User can list their own credentials via `GET /credentials` (only their own)
- [ ] User can validate credentials via `POST /credentials/{credential_id}/validate`
- [ ] User can delete their own credentials
- [ ] Credential values are encrypted at rest and never returned in full via API
- [ ] Credential compliance is tracked as part of the user's compliance score

### Technical Notes
- Maps to credential service endpoints
- User scoping: credentials filtered by owner_id from JWT

---

## NU-RA-004: Configure and Use Guardrails

**Priority:** P1
**As a** Normal User,
**I want to** apply guardrails to my agents and MOBs from available guardrail configs and templates,
**So that** my AI systems comply with safety requirements and I can add custom safety rules.

### Acceptance Criteria
- [ ] Global mandatory guardrails are automatically applied (user cannot disable)
- [ ] Department mandatory guardrails are automatically applied (user cannot disable)
- [ ] User can browse and apply optional guardrails from department templates
- [ ] User can create custom guardrails scoped to their own resources
- [ ] User can see which guardrails are applied to each agent/MOB and their source (global/department/custom)
- [ ] Guardrail violations on user's agents are visible in their activity logs

---

## NU-RA-005: Use Knowledge Bases in MOBs

**Priority:** P1
**As a** Normal User,
**I want to** bind knowledge bases to my MOBs with configurable access scopes,
**So that** my agent teams can retrieve domain knowledge during task execution.

### Acceptance Criteria
- [ ] User can bind available KBs (own, department-published, authorized) to MOBs
- [ ] Access scope configurable: all MOB members or specific agents only
- [ ] User can configure which agents within the MOB can access each KB
- [ ] KB binding does not count against a separate quota (covered by storage quota)
- [ ] KB status must be `ready` or `published` to be bound
- [ ] User can unbind KBs from MOBs at any time
