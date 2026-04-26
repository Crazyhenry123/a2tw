# EP-11: RBAC Permission Management

> Mapped to: Administrator Requirement #1

---

## US-1101: RBAC Role Hierarchy Design

**Role:** Administrator
**Story:** As a system administrator, I want a well-structured RBAC (Role-Based Access Control) system to manage resource allocation and operation permissions for different users.

### Acceptance Criteria

1. The system predefines the following role hierarchy:
   - **Super Administrator**: global management permissions
   - **Department Administrator**: manages users and resources within their department
   - **End User**: operates only their own resources
   - **Read-only User**: view-only permissions, no create/modify permissions
2. Each role is associated with a Permission Set.
3. Permission granularity covers CRUD operations for: Workspace / MOB / Agent / Skill / Knowledge Base / AI System.
4. Roles are customizable — administrators can create new roles and assign permission combinations.
5. Role hierarchy relationships are clear — higher-level roles inherit all permissions from lower-level roles.

---

## US-1102: User Resource Quota Management

**Role:** Administrator
**Story:** As a system administrator, I want to set resource quota limits for different roles or users, so that I can control resource usage and prevent abuse.

### Acceptance Criteria

1. Configurable resource quotas include:
   - Maximum number of Workspaces
   - Maximum number of MOBs per Workspace
   - Maximum number of personal AI assistants
   - Maximum number of deployed AI systems
   - Monthly token usage cap
   - Storage space cap
2. Quotas can be set uniformly by role or overridden per individual user.
3. Users receive warning notifications when approaching quota limits (80%/90%/100%).
4. After exceeding quotas, new creation operations are blocked; already running systems are unaffected.
5. Quota usage is queryable in real-time.

---

## US-1103: User Role Assignment and Management

**Role:** Administrator
**Story:** As a system administrator, I want to assign and adjust roles for users, so that permissions can be flexibly managed based on organizational structure and responsibility changes.

### Acceptance Criteria

1. Administrators can view all users and their current roles in the user management interface.
2. Support batch role modification (e.g., uniform adjustment for an entire department).
3. Role changes take effect immediately without requiring user re-login.
4. Role changes are recorded in the audit log (who, when, what changed).
5. Administrators are prevented from downgrading their own permissions (lockout prevention).

---

## US-1104: Permission Audit and Reporting

**Role:** Administrator
**Story:** As a system administrator, I want to audit permission allocation and usage, so that I can ensure permission configurations are reasonable and anomaly-free.

### Acceptance Criteria

1. Permission audit reports include:
   - User count distribution by role
   - User list for high-privilege roles
   - Permission change records for the last 30 days
   - Permission usage (which permissions are frequently/never used)
2. Reports support filtering by department, role, and time range.
3. Support exporting reports (PDF/CSV).
4. Anomalous permission usage (e.g., sensitive operations during non-business hours) is automatically flagged.

---

## US-1105: User Deprovisioning and Offboarding

**Role:** Administrator
**Story:** As a system administrator, I want a structured offboarding process for departing employees, so that access is revoked immediately and owned resources are handled according to policy.

### Acceptance Criteria

1. When an administrator triggers offboarding for a user, the following actions execute in order:
   - **Revoke all access**: user sessions are terminated and login is disabled immediately
   - **Stop running systems**: all deployed AI systems owned by the user are gracefully stopped
   - **Transfer or archive resources**: owned Workspaces, Agents, and MOBs are transferred to a designated successor or archived based on department policy
   - **Revoke and delete credentials**: all stored AWS credentials and API keys belonging to the user are revoked and permanently deleted
   - **Retain audit trail**: the user's audit log entries are preserved per the organization's data retention policy
2. The offboarding process provides a summary report listing all actions taken and their status (success/failure).
3. Offboarding can be initiated individually or in bulk (e.g., for department reorganizations).
4. The offboarding event itself is recorded in the admin audit log with the administrator who initiated it and a timestamp.
5. Resources transferred during offboarding retain their full version history and configuration.
