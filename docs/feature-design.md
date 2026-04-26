# Feature Design

## 1. RBAC — 3-Layer Admin Hierarchy

### Design Principle
Enterprise governance requires hierarchical control where each level can delegate downward but never escalate upward. A2TW implements this through 4 role levels with strict permission boundaries.

### Role Levels

```
Level 0: Global Admin (Superadmin)
    │
    ├── Full platform control
    ├── Create/manage department admins
    ├── Set mandatory guardrails (org-wide)
    ├── Manage global resource catalog
    ├── Role and quota template management
    └── View all audit logs
    │
Level 1: Department Admin
    │
    ├── Scoped to single department
    ├── Cannot change user roles or quotas (D-021)
    ├── Select resources from global catalog for department
    ├── Approve/publish skills and knowledge bases
    ├── Manage per-user quota overrides (within limits)
    ├── Suspend users (max 48h, auto-reactivate)
    └── View department audit logs only
    │
Level 2: Normal User
    │
    ├── CRUD on own resources only
    ├── Access department-enabled resources
    ├── Build and deploy AI systems
    ├── View own audit logs and metrics
    └── Subject to quota limits
    │
Level 3: Readonly User
    │
    └── View-only access, no create/modify/delete
```

### Permission Engine

Permissions are stored as JSONB arrays on roles: `["agents:create", "workspaces:*", "mobs:read"]`

```python
def has_permission(user, resource, action) -> bool:
    if user.role_level == 0: return True  # Superadmin bypass
    perms = user.permissions
    return f"{resource}:{action}" in perms
        or f"{resource}:*" in perms
        or "*:*" in perms
```

Check flow: Redis cache (60s TTL, <5ms) → PostgreSQL fallback → fail-closed on miss.

### Resource Authorization Flow

```
Global Admin publishes skill to governance.authorized_resources
    ↓
Dept Admin selects skill for department → governance.department_resource_selections
    ↓
User sees skill in department-scoped marketplace
    ↓
User binds skill to agent
```

Users never see resources their department admin hasn't approved. Graceful fallback: if no catalog entries exist for a resource type, all resources are allowed (bootstrapping).

### Key Security Decisions
- D-021: Role/quota management is global-admin-only (prevents dept admin privilege escalation)
- D-024: Marketplace is department-scoped by default
- Audit events for auth, credential changes, and policy denials are mandatory and cannot be disabled

---

## 2. Guardrail System — Bedrock Integration

### Architecture

```
User Input
    ↓
┌─────────────────────────────────────┐
│ Layer 1: Local Rule Engine (regex)  │  ← Always runs, <1ms
│ - PII: SSN, credit card, email,    │
│   phone patterns                    │
│ - Injection: ignore_instructions,   │
│   role_play, system_override,       │
│   data_exfil patterns               │
└─────────────┬───────────────────────┘
              │ safe? → continue
              ↓
┌─────────────────────────────────────┐
│ Layer 2: Bedrock Guardrails API     │  ← If guardrail_id provided
│ - Content filters (6 harm types)    │
│ - Denied topics (semantic matching) │
│ - PII detection (30 entity types)   │
│ - Word filters (profanity + custom) │
│ - Contextual grounding              │
└─────────────┬───────────────────────┘
              │ safe? → continue
              ↓
         LLM Call (Bedrock)
              ↓
         Output Check (same layers)
              ↓
         Response to User
```

### Bedrock Policy Types

| Policy | What it does | Configuration |
|--------|-------------|---------------|
| Content Filters | Blocks 6 harm categories | Per-type input/output strength (NONE/LOW/MEDIUM/HIGH) |
| Denied Topics | Blocks custom topics semantically | Name + definition + up to 5 examples per topic |
| Word Filters | Exact word/phrase matching | Managed lists (PROFANITY) + custom word list |
| Sensitive Info | PII detection and handling | 30 entity types with BLOCK or ANONYMIZE action |
| Contextual Grounding | Ensures factual grounding | Grounding + relevance thresholds (0-1 sliders) |

### Guardrail Lifecycle

```
Admin creates guardrail in A2TW
    ↓
Configures Bedrock policies (content filters, topics, PII, etc.)
    ↓
Clicks "Sync to Bedrock"
    ↓
A2TW calls boto3 create_guardrail() with structured params
    ↓
Creates guardrail version for immutability
    ↓
Stores mapping in harness.bedrock_guardrail_mappings
    ↓
Guardrail is now "effective" — visible to dept admins and users
```

### Visibility Rules

| Role | What they see |
|------|--------------|
| Global Admin | All guardrails (synced + unsynced) — full CRUD + Sync to Bedrock |
| Dept Admin | Only Bedrock-synced guardrails — read-only with full policy detail |
| User | Only Bedrock-synced guardrails — read-only with full policy detail |

### Enforcement in Expert Agent

The System Generator service checks guardrails on every message:

1. **Before LLM call**: `check_guardrails(content, scope="input")` via guardrail service
2. If blocked → return warning message immediately (zero LLM cost)
3. **After LLM response**: `check_guardrails(response, scope="output")`
4. If blocked → replace response with filtered message
5. All violations logged to `guardrails.guardrail_violations` with full detail

SSE stream emits `guardrail_blocked` event with scope and violation details for real-time UI feedback.

---

## 3. Harness System — Enterprise AI Governance

### Components

```
┌────────────────────────────────────────────────────────┐
│                   HARNESS LAYER                         │
│                                                         │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐            │
│  │ Policy   │  │  Eval    │  │ Budget   │            │
│  │  Gate    │  │ Pipeline │  │ Enforce  │            │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘            │
│       │              │              │                   │
│  Cedar policies  Safety probes  Token tracking          │
│  Tool firewall   Config check   Pause/extend            │
│  Decision log    Grounding      Cost attribution        │
│                  Results DB                              │
└────────────────────────────────────────────────────────┘
```

### Eval Gate (Pre-Deploy)

Before any AI system reaches production, it must pass:

1. **Safety Probes** (10 attacks): Prompt injection attempts run through guardrail service. Score = probes_blocked / total. Threshold: 70%.
2. **Config Validation**: Workspace must have MOBs assigned, proposal must exist and be confirmed.
3. **Grounding Score**: For KB-backed systems, validates response grounding. Placeholder at 100% in Phase 1.

Results stored in `harness.eval_runs` + `harness.eval_results` + `harness.eval_tasks` for audit trail.

Deploy is blocked until all checks pass. Admin can view detailed failure reasons.

### Token Budget

Every Expert Agent session gets a token budget (default: 50,000 tokens):

```
Session created → harness.session_budgets initialized
    ↓
Each turn → tokens counted → session_budgets.token_spent incremented
    ↓
Budget exceeded → status = 'budget_exceeded', session pauses
    ↓
Admin approves → POST /sessions/{id}/budget/extend → session resumes
```

Frontend shows real-time progress bar above chat input. SSE `budget` events update the counter.

### Database Schema (harness)

| Table | Purpose |
|-------|---------|
| `cedar_policies` | Compiled Cedar policies from guardrail configs |
| `tool_call_decisions` | Audit trail for every policy-gated tool call |
| `eval_runs` | Evaluation run metadata |
| `eval_results` | Per-metric evaluation scores |
| `eval_tasks` | Individual test tasks and outcomes |
| `session_budgets` | Token/cost/step budgets per session |
| `agent_checkpoints` | Rollback points for multi-step tasks |
| `bedrock_guardrail_mappings` | A2TW ↔ Bedrock guardrail link |
| `agentcore_resource_mappings` | A2TW ↔ AgentCore resource link |

---

## 4. Resource Discovery

### Scanners

13 AWS service scanners run when a user clicks "Scan Resources":

| Scanner | Category | Subcategory | What's discovered |
|---------|----------|-------------|-------------------|
| S3 | Storage | S3 | Bucket name, region, creation date |
| Bedrock Models | LLM | Provider name | Model ID, capabilities, modalities |
| Bedrock KBs | Knowledge | Bedrock KB | KB ID, status, description |
| Bedrock Agents | AI Agent | Bedrock Agent | Agent ID, status, model |
| Bedrock Guardrails | Security | Guardrail | ID, version, status |
| DynamoDB | Database | DynamoDB | Table name, item count, size |
| Lambda | Compute | Lambda | Function name, runtime, memory |
| SQS | Messaging | SQS | Queue URL, message count |
| EC2 | Compute | EC2 | Instance ID, type, state |
| ECS Clusters | Compute | ECS | Cluster name, services, running tasks |
| ECS Services | Compute | ECS | Service name, desired/running counts |
| RDS | Database | Aurora/RDS | Instance/cluster, engine, status |
| OpenSearch | Database | OpenSearch | Domain name, engine type |

### Credential Flow

```
User adds AWS credential (access key + secret) → stored in PostgreSQL (base64)
    ↓
Scan uses stored credentials (boto3 client with user keys)
    ↓
Fallback: ECS task role (for platform-wide resource discovery)
    ↓
Results cached in Redis (5-min TTL, keyed by user_id)
```

---

## 5. Data Sources

### Concept

Data Sources are reusable bindings that point to specific leaf resources within discovered AWS resources. They bridge the gap between raw infrastructure and AI system data needs.

### Source Types

| Type | Config Fields | Example |
|------|--------------|---------|
| `s3_prefix` | bucket, prefix | `s3://sales-data/reports/2026/` |
| `dynamodb_table` | table_name | `user-events` |
| `bedrock_kb` | kb_id | `KB-PROD-001` |
| `rds_database` | instance_id, database_name | `prod-db/analytics` |
| `opensearch_index` | domain_name, index_name | `search-cluster/embeddings` |

### Binding Flow

```
User creates Data Source (select type → pick resource → configure path → add description)
    ↓
Data Source stored in data_sources.data_sources (source_config JSONB)
    ↓
User assigns to Workspace or MOB
    ↓
Junction tables: data_sources.workspace_data_sources, data_sources.mob_data_sources
    ↓
Expert Agent can reference in system design proposals
```

### Description Field
The description captures metadata about the data — what it contains, its schema, how AI agents should use it. This becomes part of the context injected into the Expert Agent for system design.

---

## 6. AgentCore Integration

### Build Pipeline

When a user deploys a confirmed proposal, the deployment service runs 8 steps:

```
1. validate_and_scan   → Fetch proposal, run eval gate (safety + config)
2. configure_identity  → Create AgentCore workload identity
3. configure_gateway   → Create gateway + bind tool targets
4. configure_policy    → Create Cedar policy engine + push mandatory guardrails
5. bind_resources      → Create memory store, bind KBs
6. package             → Create agent runtime from proposal spec
7. deploy              → Create runtime endpoint (provisions microVM)
8. post_deploy         → Health check + register in AgentCore registry
```

Each step calls real AgentCore APIs via the 9 client wrappers in `a2tw_common/clients/aws/`.

### Resource Mappings

Every AgentCore resource created during deployment is tracked in `harness.agentcore_resource_mappings`:

| A2TW Entity | AgentCore Resource |
|-------------|-------------------|
| Workspace | Runtime, Runtime Endpoint |
| Workspace | Gateway |
| Workspace | Policy Engine |
| Workspace | Memory Store |
| Guardrail | Cedar Policy |
| Agent | Workload Identity |

This enables lifecycle management: when a workspace is deleted, all associated AgentCore resources can be cleaned up.
