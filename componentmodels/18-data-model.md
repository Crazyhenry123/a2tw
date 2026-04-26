# Data Model Overview

## 1. Data Store Strategy

| Store | Technology | Purpose | Services |
|-------|-----------|---------|----------|
| **Primary Relational** | Aurora PostgreSQL Serverless v2 | Strong consistency, relational data, complex queries | Identity, Agent, Skill, MOB, Workspace, Guardrail, Admin |
| **High-Throughput KV** | DynamoDB | Append-heavy workloads, low-latency key lookups | Credential, Deployment, Notification, Audit, Monitoring |
| **Cache / Session** | ElastiCache Redis | Permission cache, session data, dashboard snapshots, rate-limit counters | All services |
| **Object Storage** | S3 | Documents, artifacts, exports, archives | Skill, KB, Deployment, Logging, Admin |
| **Search / Analytics** | OpenSearch Serverless | Full-text log search, error analysis | Logging |
| **Vector Store** | Bedrock Knowledge Base (OpenSearch Serverless) | RAG retrieval for knowledge bases | Knowledge Base |
| **Metrics** | CloudWatch | Time-series metrics | Monitoring |
| **Tracing** | X-Ray | Distributed tracing | Logging |

## 2. Aurora PostgreSQL — Relational Schema

### 2.1 Entity Relationship Diagram (Logical)

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│     User     │────<│   Agent      │────<│AgentSkillBind│
│              │     │              │     │              │
│  id          │     │  id          │     │  agent_id    │
│  cognito_sub │     │  user_id (FK)│     │  skill_id(FK)│
│  email       │     │  name        │     └──────────────┘
│  department  │     │  role_type   │            │
│  job_title   │     │  model_id    │            │
│  role_id (FK)│     │  system_prompt│           ▼
└──────┬───────┘     │  status      │     ┌──────────────┐
       │             └──────┬───────┘     │    Skill     │
       │                    │             │              │
       │             ┌──────┴───────┐     │  id          │
       │             │ AgentHarness │     │  name        │
       │             │              │     │  skill_type  │
       │             │  agent_id(PK)│     │  source      │
       │             │  input_spec  │     │  status      │
       │             │  output_spec │     └──────┬───────┘
       │             │  tool_failure│            │
       │             │  timeout     │     ┌──────┴───────┐
       │             │  boundaries  │     │ SkillVersion │
       │             └──────────────┘     │              │
       │                                  │  skill_id(FK)│
       ▼                                  │  version_num │
┌──────────────┐                          │  definition  │
│     Role     │                          │  input_schema│
│              │                          │  output_schema│
│  id          │                          └──────────────┘
│  name        │
│  level       │     ┌──────────────┐     ┌──────────────┐
│  permissions │     │     MOB      │────<│  MOBMember   │
│  quota_tmpl  │     │              │     │              │
└──────────────┘     │  id          │     │  mob_id (FK) │
                     │  user_id (FK)│     │  agent_id(FK)│
                     │  name        │     │  role_in_mob │
                     │  topology    │     └──────────────┘
                     │  status      │
                     └──────┬───────┘
                            │
              ┌─────────────┼─────────────┐
              ▼             ▼             ▼
       ┌────────────┐┌────────────┐┌────────────┐
       │MOBMemory   ││MOBSandbox  ││MOBHarness  │
       │Config      ││Config      ││            │
       │            ││            ││            │
       │ mob_id(PK) ││ mob_id(PK) ││ mob_id(PK) │
       └────────────┘└────────────┘└────────────┘

┌──────────────┐     ┌──────────────┐
│  Workspace   │────<│WorkspaceMOB  │
│              │     │              │
│  id          │     │workspace_id  │
│  user_id (FK)│     │mob_id (FK)   │
│  name        │     └──────────────┘
│  status      │
└──────┬───────┘
       │
       ├──── WorkspaceMemoryConfig (1:1)
       ├──── WorkspaceValidationConfig (1:1)
       ├──── WorkspaceObservabilityConfig (1:1)
       └──── ExpertAgentConfig (1:1)

┌──────────────┐     ┌──────────────┐
│ Guardrail    │     │ Guardrail    │
│ Config       │     │ Template     │
│              │     │              │
│  id          │     │  id          │
│  owner_id    │     │  owner_id    │
│  scope_type  │     │  is_mandatory│
│  rules (JSON)│     │  input_rules │
│  is_mandatory│     │  output_rules│
└──────────────┘     │  behavioral  │
                     └──────────────┘

┌──────────────┐     ┌──────────────┐
│ Generation   │────>│  System      │
│ Session      │     │  Proposal    │
│              │     │              │
│  id          │     │  id          │
│  workspace_id│     │  workspace_id│
│  messages[]  │     │  version     │
│  proposal_id │     │  system_type │
└──────────────┘     │  architecture│
                     │  status      │
                     └──────────────┘

┌──────────────┐
│ Knowledge    │
│ Base         │
│              │
│  id          │
│  owner_id    │
│  source_type │
│  status      │
│  bedrock_kb_id│
└──────────────┘

┌──────────────┐
│ SkillApproval│
│              │
│  id          │
│  skill_id    │
│  submitted_by│
│  reviewer_id │
│  status      │
└──────────────┘

┌──────────────┐
│ Permission   │
│ Request      │
│              │
│  id          │
│  user_id     │
│  current_pol │
│  requested   │
│  justification│
│  status      │
└──────────────┘
```

### 2.2 Database Separation

Each service owns its own schema within a shared Aurora cluster (schema-per-service isolation):

| Schema | Owner Service | Key Tables |
|--------|-------------|------------|
| `identity` | Identity & Access | users, roles, quota_templates, quota_usage |
| `agents` | Agent Management | agents, agent_harness, agent_skill_bindings, agent_templates |
| `skills` | Skill Registry | skills, skill_versions, skill_approvals |
| `mobs` | MOB Orchestration | mobs, mob_members, mob_memory_config, mob_sandbox_config, mob_harness |
| `workspaces` | Workspace | workspaces, workspace_mobs, workspace_*_config, expert_agent_config |
| `generator` | System Generator | generation_sessions, system_proposals |
| `guardrails` | Guardrail | guardrail_configs, guardrail_templates, guardrail_violations |
| `knowledge` | Knowledge Base | knowledge_bases |
| `governance` | Admin & Governance | iam_policy_templates, scan_results, permission_requests, compliance_scores |

Cross-schema references use UUID foreign keys resolved at the application layer (no DB-level cross-schema FK constraints).

## 3. DynamoDB Tables

| Table | Partition Key | Sort Key | Service | Purpose |
|-------|-------------|----------|---------|---------|
| `credential-metadata` | `user_id` | `credential_id` | Credential | Credential metadata (masked) |
| `deployments` | `deployment_id` | — | Deployment | Deployment records |
| `deployment-versions` | `deployment_id` | `version` | Deployment | Version history |
| `notifications` | `user_id` | `notification_id` | Notification | User notification feed |
| `admin-messages` | `message_id` | — | Notification | Admin private messages |
| `audit-events` | `resource_type#resource_id` | `timestamp` | Audit | Immutable audit trail |
| `workspace-memory` | `workspace_id#key` | `version` | Workspace | Global Memory state |
| `monitoring-metrics` | `system_id#metric` | `timestamp` | Monitoring | Aggregated dashboard metrics |

## 4. S3 Buckets

| Bucket | Purpose | Lifecycle |
|--------|---------|-----------|
| `a2tw-avatars-{env}` | User avatar images | Keep indefinitely |
| `a2tw-skill-artifacts-{env}` | Skill code packages and test fixtures | Keep while Skill exists |
| `a2tw-knowledge-docs-{env}` | Knowledge base source documents | Keep while KB exists |
| `a2tw-deployment-artifacts-{env}` | Packaged deployment bundles | Keep last 10 versions |
| `a2tw-system-specs-{env}` | Exported system proposals (JSON/YAML) | Keep indefinitely |
| `a2tw-benchmark-datasets-{env}` | Validation benchmark data | Keep while workspace exists |
| `a2tw-logs-archive-{env}` | Archived logs from CloudWatch | Glacier after 90 days |
| `a2tw-audit-archive-{env}` | Archived audit records | Glacier after 1 year |
| `a2tw-reports-{env}` | Generated PDF/CSV reports | Expire after 30 days |

## 5. Redis Key Patterns

| Pattern | Purpose | TTL |
|---------|---------|-----|
| `perm:{userId}:{resource}:{action}` | Permission check cache | 60s |
| `quota:{userId}:{type}` | Current quota usage | 300s |
| `guardrail:{agentId}` | Effective guardrail config | 60s |
| `resource:{userId}` | Discovered AWS resources | 300s |
| `dashboard:{userId}` | Dashboard snapshot | 15s |
| `rate:{userId}:{endpoint}` | Rate-limit counter | sliding window |
| `session:{sessionId}` | User session data | 24h |
