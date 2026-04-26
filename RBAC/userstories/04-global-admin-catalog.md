# Global Admin — Resource Catalog & Authorization

## GA-RC-001: Authorize Resources for Platform Use

**Priority:** P0
**As a** Global Admin,
**I want to** build and maintain a catalog of authorized resources (skills, MCP servers, tools, models, knowledge bases),
**So that** only vetted and approved resources are available for department and user consumption.

### Acceptance Criteria
- [ ] Global Admin can add resources to the authorized catalog with type, metadata, and status
- [ ] Supported resource types: `skill`, `mcp_server`, `tool`, `model`, `knowledge_base`
- [ ] Each resource has a status: `active` / `suspended` / `deprecated`
- [ ] Only `active` resources are visible to Department Admins for selection
- [ ] Adding a resource to the catalog is logged in the audit system
- [ ] Resources can be tagged with categories and descriptions for discoverability

### Technical Notes
- Maps to `governance.authorized_resources` table
- `authorized_by` references the Global Admin user_id

---

## GA-RC-002: Authorize Resources by Department Function

**Priority:** P0
**As a** Global Admin,
**I want to** authorize specific resources for specific departments based on their function,
**So that** departments only have access to resources relevant to their business needs (e.g., engineering dept gets code execution skills, finance dept gets data analysis skills).

### Acceptance Criteria
- [ ] Global Admin can assign authorized resources to one or more departments
- [ ] Assignment is stored as a many-to-many relationship (resource ↔ department)
- [ ] Department Admins can only see and select from resources authorized for their department
- [ ] Normal Users can only use resources that are both globally authorized AND department-selected
- [ ] Revoking a department's access to a resource warns if it is currently in active use
- [ ] Revocation does not immediately break running systems but prevents new bindings

### Technical Notes
- Maps to `governance.department_resource_selections` table
- Two-layer authorization: global catalog → department selection → user access

---

## GA-RC-003: Manage Skill Approval Workflow

**Priority:** P0
**As a** Global Admin,
**I want to** review and approve/reject skills submitted by users and Department Admins,
**So that** only safe, tested, and appropriate skills enter the platform's skill marketplace.

### Acceptance Criteria
- [ ] Skills submitted for approval appear in the Global Admin's approval queue
- [ ] Approval view shows: skill definition, version, input/output schema, test cases, security scan result
- [ ] Global Admin can approve, reject, or request changes with a review comment
- [ ] Approved skills transition to `published` status and appear in the marketplace
- [ ] Rejected skills are returned to the submitter with feedback
- [ ] Approval decisions are logged with reviewer identity and timestamp

### Technical Notes
- Maps to `skills.skill_approval` table
- Skill status flow: draft → pending_approval → approved → published (or rejected/changes_requested)

---

## GA-RC-004: Manage Department Knowledge Bases

**Priority:** P1
**As a** Global Admin,
**I want to** view and manage all knowledge bases across departments,
**So that** I can ensure knowledge resources are appropriate, non-duplicative, and compliant with data governance policies.

### Acceptance Criteria
- [ ] Global Admin can view all knowledge bases regardless of owner or department
- [ ] Global Admin can suspend or delist a knowledge base that violates policies
- [ ] Global Admin can view knowledge base metadata: document count, last indexed, source type, scope
- [ ] Knowledge bases with sensitive content can be flagged for review

### Technical Notes
- Maps to `knowledge.knowledge_base` and `governance.department_knowledge_bases` tables

---

## GA-RC-005: Manage Model Authorization

**Priority:** P1
**As a** Global Admin,
**I want to** control which LLM models (Bedrock model IDs) are available on the platform,
**So that** I can manage costs, enforce model governance, and ensure only approved models are used for agent configuration.

### Acceptance Criteria
- [ ] Global Admin maintains a list of authorized model IDs
- [ ] Agent creation and Expert Agent configuration only allow selection from authorized models
- [ ] Model authorization can be scoped by department (e.g., only certain departments get access to expensive models)
- [ ] Unauthorized model usage attempts are blocked and logged

---

## GA-RC-006: View Resource Usage Across Platform

**Priority:** P1
**As a** Global Admin,
**I want to** see which authorized resources are most/least used across the platform,
**So that** I can make informed decisions about which resources to promote, deprecate, or investigate.

### Acceptance Criteria
- [ ] Dashboard shows resource usage: how many agents/MOBs bind each skill, how many workspaces reference each KB
- [ ] Resources with zero usage are highlighted for potential cleanup
- [ ] Usage trends over time for each resource type
- [ ] Export capability for resource utilization reports
