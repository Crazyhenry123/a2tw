# EP-16: Multi-Tenancy and Data Isolation

> Mapped to: Administrator Requirement (Cross-cutting Security)

---

## US-1601: User Data Isolation

**Role:** Administrator / End User
**Story:** As an enterprise employee, I want assurance that no other user can view, access, query, or modify any of my resources, so that my work and configurations remain private and secure.

### Acceptance Criteria

1. User A cannot view, access, query, or modify any resource (Agent, MOB, Workspace, credential, Skill, Knowledge Base, deployed AI system) owned by User B, unless explicitly shared.
2. Data isolation is enforced at both the API layer (authorization middleware rejects unauthorized requests) and the database query layer (all queries are scoped to the authenticated user's ownership or explicit sharing grants).
3. Attempting to access another user's resource by direct URL or API call returns a 403 Forbidden response with no resource metadata leaked.
4. Automated integration tests validate isolation by verifying that cross-user resource access attempts fail for all resource types.
5. Resource listing endpoints (e.g., "list my workspaces") never return resources owned by other users.

### Technical Notes

- Implement tenant-scoping middleware that injects user/tenant filters into all database queries.
- Pair with penetration testing to verify no data leakage paths exist.

---

## US-1602: Agent Runtime Isolation

**Role:** Administrator / End User
**Story:** As an enterprise employee, I want running Agents to only access tools, credentials, and knowledge bases that are authorized to their owner, so that shared infrastructure does not create cross-user data leakage.

### Acceptance Criteria

1. A running Agent can only invoke tools and access credentials that belong to (or are explicitly shared with) the Agent's owner.
2. Agents deployed within a shared Workspace cannot access another user's tool credentials, API keys, or private knowledge bases.
3. Runtime isolation is enforced at the AgentCore execution layer; credential injection only provides credentials the Agent is authorized to use.
4. Violations of runtime isolation are logged as security events and trigger an alert to the resource owner and administrators.

### Technical Notes

- Credential injection should use a scoped secrets manager that filters by ownership.
- Consider network-level isolation (e.g., separate execution contexts) for high-security deployments.

---

## US-1603: Log and Audit Data Isolation

**Role:** Administrator / End User
**Story:** As an enterprise employee, I want to only see logs and audit trails for resources I own, so that operational data from other users is not visible to me.

### Acceptance Criteria

1. Users can only view execution logs, error logs, and audit trails for resources they own or that have been explicitly shared with them.
2. Department administrators can view logs for resources within their department's jurisdiction, but not logs from other departments.
3. Super administrators can view all logs across the platform, subject to audit logging of their own access.
4. Log query APIs enforce the same ownership/sharing scoping as resource APIs; direct log IDs cannot be used to bypass access controls.
5. Log exports (CSV/PDF) are scoped to the requesting user's authorized resources only.
