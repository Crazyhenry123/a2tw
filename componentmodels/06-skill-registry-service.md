# Component Model: Skill Registry Service

## 1. Overview

Central registry and marketplace for all Skills in the system — system-preset, organization-distributed, and user-created. Manages the full Skill lifecycle including creation, versioning, approval workflows, distribution, and retirement.

## 2. Mapped User Stories

- **EP-03**: US-0302 (Skill marketplace), US-0304 (custom Skill creation), US-0305 (approval workflow)
- **EP-12**: US-1201 (admin distribute Skills), US-1203 (compliance review), US-1204 (approve user Skills)

## 3. Responsibilities

1. **Skill Catalog**: serve browsable/searchable marketplace of all available Skills.
2. **Skill Definition**: store Skill definitions (API configs, code, prompt templates, I/O schemas).
3. **Version Management**: maintain immutable versions; each edit creates a new version.
4. **Approval Workflow**: route custom Skills through admin approval with security scan integration.
5. **Distribution**: admin publishes organization-level Skills scoped to departments/roles.
6. **Security Scanning**: trigger automated code/dependency scanning before approval (see section 3.1 below).
7. **Compatibility Metadata**: declare which role types and model capabilities a Skill requires.

### 3.1 Skill Code Security Scanning Pipeline

All custom Skills must pass a mandatory security scanning pipeline before admin approval. Scans run automatically on submission (`submit-approval`) and again before final admin approval.

| Stage | Tool | What It Checks |
|-------|------|---------------|
| **Static Analysis (SAST)** | AWS CodeGuru + custom rules | Hardcoded credentials (API keys, passwords, tokens), dangerous imports (`os.system`, `subprocess`, `eval`), network calls to unauthorized endpoints, excessive filesystem access |
| **Dependency Scanning** | AWS Inspector / Snyk integration | Third-party packages checked against CVE databases; flag known vulnerabilities with severity ratings; block `critical` and `high` CVEs |
| **Sandbox Execution** | Isolated Lambda sandbox (no network access) | Run Skill with its declared test cases in a sandboxed Lambda with VPC endpoints removed; verify it produces only expected outputs; detect unexpected outbound connection attempts, file writes, or environment variable reads |
| **Behavioral Analysis** | Custom adversarial test harness | Invoke Skill with adversarial inputs (prompt injection payloads, credential-harvesting prompts, exfiltration-shaped outputs); flag Skills that attempt to read credentials from environment, encode data in outputs, or make DNS lookups |

**Workflow integration**:
- Scan results are stored in `SkillVersion.security_scan_result` (JSONB) with per-stage pass/fail, findings, and severity.
- Scan results are displayed in the admin approval interface (US-1204) alongside the Skill code and test cases.
- Skills that fail any security scan stage **cannot be approved** — the admin must request changes and the submitter must fix and resubmit.
- **Weekly re-scan**: all approved/published Skills are re-scanned weekly against updated CVE databases. If new vulnerabilities are found, an alert is sent to the Skill owner and organization admins, and the Skill is flagged for review (status remains `published` but a `SecurityRescanAlert` event is emitted).
8. **AgentCore Registry Sync**: on approval/publish, sync tool-type Skills to AgentCore Registry for runtime discovery; register as Gateway targets.
9. **Tool Credential Orchestration**: when a Skill requires external credentials (OAuth, API key), delegate storage to AgentCore Identity Token Vault via Credential Service.

## 4. Technology Stack

| Layer | Technology |
|-------|-----------|
| Runtime | Python 3.12 / FastAPI |
| Database | Aurora PostgreSQL — Skill metadata, versions, approvals |
| Object Storage | S3 — Skill code artifacts, test fixtures |
| Search | PostgreSQL full-text search (pg_trgm) |
| Security Scanner | AWS CodeGuru / custom Lambda-based scanner |

## 5. API Surface

| Method | Path | Description | Stories |
|--------|------|-------------|---------|
| GET | /api/v1/skills | List/search Skills (marketplace) | US-0302 |
| GET | /api/v1/skills/:id | Get Skill detail | US-0302 |
| GET | /api/v1/skills/:id/versions | List versions | US-0304 |
| POST | /api/v1/skills | Create custom Skill (status=draft) | US-0304 |
| PUT | /api/v1/skills/:id | Update draft Skill | US-0304 |
| POST | /api/v1/skills/:id/test | Run test cases | US-0304 |
| POST | /api/v1/skills/:id/submit-approval | Submit for approval | US-0305 |
| POST | /api/v1/admin/skills | Create org-level Skill | US-1201 |
| PUT | /api/v1/admin/skills/:id/publish | Publish org Skill | US-1201 |
| PUT | /api/v1/admin/skills/:id/delist | Delist org Skill | US-1201 |
| GET | /api/v1/admin/skills/approvals | List pending approvals | US-1204 |
| POST | /api/v1/admin/skills/approvals/:id | Approve/reject/request-changes | US-1204 |

## 6. Data Model

```
Skill {
  id: UUID (PK)
  name: String
  description: Text
  category: String
  skill_type: Enum(tool_invocation, knowledge_retrieval, code_execution, composite)
  source: Enum(system, organization, user)
  owner_id: UUID  // User or admin who created it
  scope: JSONB    // { departments: [], role_types: [] }
  security_level: Enum(public, internal, confidential)
  status: Enum(draft, pending_approval, approved, published, delisted)
  compatible_role_types: String[]
  current_version_id: UUID (FK → SkillVersion)
  created_at, updated_at: Timestamp
}

SkillVersion {
  id: UUID (PK)
  skill_id: UUID (FK → Skill)
  version_number: Int
  definition: JSONB    // { api_config?, code_artifact_s3_key?, prompt_template? }
  input_schema: JSONB  // JSON Schema
  output_schema: JSONB // JSON Schema
  test_cases: JSONB[]
  security_scan_result: JSONB?
  created_at: Timestamp
}

SkillApproval {
  id: UUID (PK)
  skill_id: UUID (FK → Skill)
  version_id: UUID (FK → SkillVersion)
  submitted_by: UUID (FK → User)
  reviewer_id: UUID? (FK → User)
  status: Enum(pending, approved, rejected, changes_requested)
  review_comment: Text?
  submitted_at, reviewed_at: Timestamp
}
```

## 7. Approval Workflow State Machine

```
draft → pending_approval → approved → published
                        ↘ rejected → draft (user edits and resubmits)
                        ↘ changes_requested → draft
```

## 7.5 AgentCore Sync (Dual Registry Pattern)

Our Skill Registry is the **authoring layer**; AgentCore Registry is the **runtime discovery layer**:

```
Skill approved / Org Skill published:
    → Skill Registry Service:
        1. Publish tool definition to AgentCore Registry
           (via AgentCore Adapter: PublishTool)
        2. Register as Gateway target for Workspace Gateways
           (via AgentCore Adapter: CreateGatewayTarget + SyncTargets)
        3. If tool has credentials:
           Store in AgentCore Identity Token Vault
           (via Credential Service → AgentCore Adapter)

Skill delisted:
    → Unpublish from AgentCore Registry
    → Remove Gateway target
    → Delete associated Token Vault credentials
```

At runtime, agents discover tools via AgentCore Registry semantic search and invoke them through the Workspace Gateway — never through our Skill Registry Service directly.

## 8. Events Published

| Event | Trigger | Consumers |
|-------|---------|-----------|
| `SkillSubmittedForApproval` | User submits Skill | Notification (admin), Audit |
| `SkillApproved` | Admin approves | Notification (user), Audit |
| `SkillRejected` | Admin rejects | Notification (user), Audit |
| `SkillPublished` | Org Skill published | Audit |
| `SkillDelisted` | Org Skill delisted | Agent Management (warn if in use), Audit |

## 9. Deployment

| Setting | Value |
|---------|-------|
| Runtime | ECS Fargate |
| CPU / Memory | 0.5 vCPU / 1GB |
| Min / Max tasks | 2 / 4 |
