# Component Model: Admin & Governance Service

## 1. Overview

Backend for the Admin Portal — resource usage analytics, AWS permission management, security scanning orchestration, and compliance scoring. Aggregates data from multiple services to provide administrative oversight and governance capabilities.

## 2. Mapped User Stories

- **EP-13**: US-1301 (global overview), US-1302 (department usage), US-1303 (employee usage), US-1304 (report export)
- **EP-14**: US-1401 (manage AWS permissions), US-1402 (least-privilege recommendations), US-1403 (permission change approval), US-1404 (batch permission management)
- **EP-15**: US-1501 (security scanning), US-1502 (suspicious finding alerts), US-1503 (private messages), US-1504 (compliance score)

## 3. Responsibilities

1. **Usage Analytics**: aggregate and compute resource usage metrics by org/department/user.
2. **Report Generation**: produce monthly summaries, cost allocation, activity reports in PDF/CSV.
3. **AWS Permission Management**: manage IAM policy templates, apply/rollback policies, batch operations.
4. **Least-Privilege Recommender**: analyze usage history to suggest minimal permission policies.
5. **Security Scanning**: orchestrate periodic scans of Harness, guardrail, and sandbox configs.
6. **Compliance Scoring**: compute weighted security scores per user and department.
7. **Permission Change Workflow**: process user permission expansion requests.

## 4. Technology Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.12 / FastAPI |
| Database | Aurora PostgreSQL — permission policies, scan results, approval records |
| Analytics | Aggregate from CloudWatch Metrics + Monitoring Service |
| Report Generation | WeasyPrint (PDF) + csv module |
| Scheduler | Amazon EventBridge Scheduler — periodic scans, report generation |
| AWS IAM | boto3 IAM client — policy management |

## 5. API Surface

### Usage Analytics (EP-13)

| Method | Path | Description | Stories |
|--------|------|-------------|---------|
| GET | /api/v1/admin/usage/overview | Global usage dashboard data | US-1301 |
| GET | /api/v1/admin/usage/departments/:id | Department usage detail | US-1302 |
| GET | /api/v1/admin/usage/users/:id | Employee usage detail | US-1303 |
| POST | /api/v1/admin/usage/reports | Generate usage report | US-1304 |
| GET | /api/v1/admin/usage/reports/:id | Download generated report | US-1304 |

### AWS Permission Management (EP-14)

| Method | Path | Description | Stories |
|--------|------|-------------|---------|
| GET | /api/v1/admin/aws-permissions | List all users' permission configs | US-1401 |
| GET | /api/v1/admin/aws-permissions/templates | List IAM policy templates | US-1401 |
| POST | /api/v1/admin/aws-permissions/templates | Create policy template | US-1401 |
| PUT | /api/v1/admin/aws-permissions/users/:id | Apply policy to user | US-1401 |
| POST | /api/v1/admin/aws-permissions/batch | Batch apply by dept/role | US-1404 |
| POST | /api/v1/admin/aws-permissions/rollback/:id | Rollback policy change | US-1402 |
| GET | /api/v1/admin/aws-permissions/recommendations/:userId | Least-privilege recommendation | US-1402 |
| GET | /api/v1/admin/aws-permissions/requests | List pending permission requests | US-1403 |
| POST | /api/v1/admin/aws-permissions/requests/:id | Approve/reject request | US-1403 |
| POST | /api/v1/aws-permissions/request | User submits permission request | US-1403 |

### Audit Configuration

| Method | Path | Description |
|--------|------|-------------|
| GET | /api/v1/admin/audit/config | Get all audit configs (global + overrides) |
| PUT | /api/v1/admin/audit/config/global | Set global audit level |
| PUT | /api/v1/admin/audit/config/department/:deptId | Set department audit level override |
| PUT | /api/v1/admin/audit/config/user/:userId | Set user audit level override |
| DELETE | /api/v1/admin/audit/config/department/:deptId | Remove department override (inherit global) |
| DELETE | /api/v1/admin/audit/config/user/:userId | Remove user override (inherit dept/global) |
| GET | /api/v1/admin/audit/config/cost-estimate | Estimate monthly cost for current config |
| PUT | /api/v1/admin/audit/config/query-engine | Toggle batch (Athena) vs real-time (OpenSearch) mode |

### Security Scanning (EP-15)

| Method | Path | Description | Stories |
|--------|------|-------------|---------|
| GET | /api/v1/admin/security/scans | List scan history | US-1501 |
| POST | /api/v1/admin/security/scans | Trigger manual scan | US-1501 |
| GET | /api/v1/admin/security/scans/:id | Get scan results | US-1501 |
| GET | /api/v1/admin/security/alerts | List security alerts | US-1502 |
| PUT | /api/v1/admin/security/alerts/:id | Update alert status | US-1502 |
| GET | /api/v1/admin/security/scores | Compliance scores overview | US-1504 |
| GET | /api/v1/admin/security/scores/:userId | User compliance score detail | US-1504 |

## 6. Security Scanner Architecture

```
EventBridge Scheduler (daily at 02:00 UTC)
    → SecurityScanRequested event
        → Admin & Governance Service (scan orchestrator)
            ├── Fetch all Agent Harness configs (Agent Service)
            ├── Fetch all MOB Harness + sandbox configs (MOB Service)
            ├── Fetch all Guardrail configs (Guardrail Service)
            ├── Fetch all Credential statuses (Credential Service)
            └── For each user:
                 → Run rule engine against configs
                 → Classify findings: HIGH / MEDIUM / LOW / COMPLIANT
                 → Compute compliance score
                 → Store results
                 → If HIGH findings: EventBridge → Notification (immediate alert)
                 → Generate daily summary report
```

### Scan Rules (examples)

| Rule | Severity | Description |
|------|----------|-------------|
| No Harness configured | HIGH | Agent has no behavioral boundaries |
| Guardrails disabled | HIGH | No input/output filtering on model |
| Sandbox allows all network | MEDIUM | Tool sandbox has unrestricted network access |
| Credential expired | HIGH | AWS credential past expiration |
| Permission exceeds recommendation | MEDIUM | User has more permissions than needed |
| No output validation | LOW | MOB has no output validation rules |

## 7. Compliance Score Computation

```
Score = (
    harness_completeness * 0.25 +
    guardrail_enablement * 0.25 +
    credential_compliance * 0.20 +
    incident_score * 0.15 +
    remediation_timeliness * 0.15
) * 100

Each dimension: 0.0 (worst) to 1.0 (best)

Labels:
  > 90: Excellent
  70-90: Good
  50-70: Needs Improvement
  < 50: High Risk
```

## 8. Least-Privilege Recommender

```
1. Fetch user's resource access logs (last 30 days) from Audit Service
2. Extract unique service:action pairs actually used
3. Generate minimal IAM policy containing only used permissions
4. Compare with current policy → highlight excess permissions
5. Return recommendation with:
   - Current policy summary
   - Recommended policy
   - Excess permissions list
   - Impact assessment (features that would still work)
```

## 9. Events Published

| Event | Trigger | Consumers |
|-------|---------|-----------|
| `SecurityScanCompleted` | Scan finished | Notification |
| `SecurityScanFinding` | HIGH risk finding | Notification (immediate) |
| `ComplianceScoreChanged` | Score update | BFF (admin dashboard) |
| `PermissionRequestSubmitted` | User requests more permissions | Notification (admin) |
| `PermissionChangeApplied` | Admin applies policy | Audit, Notification (user) |

## 10. Deployment

| Setting | Value |
|---------|-------|
| Runtime | ECS Fargate |
| CPU / Memory | 1 vCPU / 2GB (scan + report generation) |
| Min / Max tasks | 2 / 4 |
