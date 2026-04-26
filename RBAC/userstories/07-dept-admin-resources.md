# Department Admin — Resource Curation

## DA-RS-001: Select Resources from Global Catalog

**Priority:** P0
**As a** Department Admin,
**I want to** browse and select resources from the global catalog that the Global Admin has authorized for my department,
**So that** my department members can use these vetted resources in their AI systems.

### Acceptance Criteria
- [ ] Department Admin can view all resources authorized for their department from `governance.authorized_resources` + `governance.department_resource_selections`
- [ ] Resources are browsable by type: skills, MCP servers, tools, models, knowledge bases
- [ ] Department Admin can enable/disable specific resources for their department members
- [ ] Enabling a resource makes it immediately available to all department members
- [ ] Disabling a resource does not break running systems but prevents new bindings
- [ ] Selection changes are audit-logged

### Technical Notes
- Two-layer model: Global Admin authorizes resources per department → Department Admin curates subset for members

---

## DA-RS-002: View Department Resource Inventory

**Priority:** P1
**As a** Department Admin,
**I want to** view a complete inventory of all resources available to and in use by my department,
**So that** I can understand the resource landscape and make informed curation decisions.

### Acceptance Criteria
- [ ] Inventory shows: globally authorized resources (available), department-selected resources (enabled), resources in active use
- [ ] For each resource: name, type, description, usage count (how many agents/MOBs/workspaces use it)
- [ ] Resources can be sorted by usage, type, or name
- [ ] Unused enabled resources are highlighted for potential cleanup

---

## DA-RS-003: Manage Department Knowledge Bases

**Priority:** P0
**As a** Department Admin,
**I want to** create, manage, and publish knowledge bases for my department,
**So that** department members have access to curated domain knowledge for their AI systems.

### Acceptance Criteria
- [ ] Department Admin can create knowledge bases with source type: S3 path, manual upload, or Bedrock KB
- [ ] Knowledge bases can be scoped to: entire department or specific members
- [ ] Department Admin can trigger re-indexing of knowledge bases
- [ ] Knowledge base status visible: draft / indexing / ready / error / published
- [ ] Published knowledge bases appear in member's available resources
- [ ] Department Admin can unpublish or archive knowledge bases

### Technical Notes
- Maps to `governance.department_knowledge_bases` and `knowledge.knowledge_base`

---

## DA-RS-004: Configure Department-Level Guardrails

**Priority:** P1
**As a** Department Admin,
**I want to** create department-specific guardrails that apply to all AI systems within my department,
**So that** I can enforce department-specific policies on top of the global mandatory guardrails.

### Acceptance Criteria
- [ ] Department Admin can create guardrail configs scoped to their department
- [ ] Department guardrails are additive — they supplement (not override) global mandatory guardrails
- [ ] Department guardrails can be set as mandatory for the department
- [ ] Members can see which guardrails are global-mandatory, department-mandatory, and optional

---

## DA-RS-005: Request Resources from Global Admin

**Priority:** P2
**As a** Department Admin,
**I want to** request that the Global Admin authorize additional resources for my department,
**So that** I can expand my department's capabilities when new needs arise.

### Acceptance Criteria
- [ ] Department Admin can submit a resource request specifying: resource type, justification, urgency
- [ ] Global Admin receives the request as a notification/task
- [ ] Request status is trackable: pending / approved / denied
- [ ] Approved requests automatically add the resource to the department's authorized set
- [ ] Request history is maintained for audit purposes
