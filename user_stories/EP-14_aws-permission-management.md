# EP-14: AWS Permission Management

> Mapped to: Administrator Requirement #4

---

## US-1401: Manage User AWS Permissions

**Role:** Administrator
**Story:** As an AWS account administrator, I want to manage AWS permissions for each department employee, so that permissions follow the principle of least privilege while ensuring all features function properly.

### Acceptance Criteria

1. The management interface displays all users' AWS permission configurations:
   - User name, department, current IAM policy summary
   - Permission scope (list of accessible services and resources)
   - Permission level marking (minimal / standard / extended)
2. Administrators can configure IAM permission policy templates for users/departments.
3. Permission policy templates are predefined by role type (e.g., Data Analysts only need S3 + Athena + Bedrock).

---

## US-1402: Least Privilege Policy Recommendations

**Role:** Administrator
**Story:** As an AWS account administrator, I want the system to recommend least privilege policies based on users' actual usage, so that permissions are minimized while ensuring functionality.

### Acceptance Criteria

1. The system analyzes user resource usage history (last 30 days) and generates recommended least privilege policies.
2. The recommendation report compares current permissions with recommended permissions, highlighting excess permissions.
3. Administrators can apply recommended policies with one click or manually adjust before applying.
4. An impact assessment is provided before applying a new policy (listing potentially affected features).
5. If a user reports feature issues within 24 hours of a policy change, one-click rollback is supported.

---

## US-1403: Permission Change Approval Workflow

**Role:** Administrator / End User
**Story:** As an administrator, I want user permission change requests to go through an approval process; as an end user, I want to submit requests when I need additional permissions.

### Acceptance Criteria

1. Users can submit permission expansion requests through the system, stating required permissions and business justification.
2. Requests are automatically routed to the corresponding department administrator.
3. The admin approval interface displays: current permissions, requested permissions, permission diff comparison, security risk assessment.
4. Approval results automatically notify the user; approved permissions take effect immediately.
5. Permission request and approval records are fully retained.

---

## US-1404: Batch Permission Management

**Role:** Administrator
**Story:** As an AWS account administrator, I want to manage AWS permissions in batch by department or role, so that I can efficiently manage large numbers of users.

### Acceptance Criteria

1. Support batch setting of uniform IAM permission policies by department.
2. Support batch applying permissions by role template (e.g., all "Data Analyst" roles get unified permissions).
3. Impact scope and assessment are displayed before batch operations.
4. Batch operations support rollback (pre-operation state is recorded).
5. New employees joining a department automatically inherit the department's default permissions.
