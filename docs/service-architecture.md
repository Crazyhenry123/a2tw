# Service Architecture

## Overview

A2TW follows a two-plane microservices architecture deployed on AWS ECS Fargate.

```
┌─────────────────────────────────────────────────────────────────┐
│  CONTROL PLANE (8 FastAPI services on ECS Fargate)              │
│                                                                  │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐          │
│  │ Identity │ │Credential│ │  Core    │ │ System   │          │
│  │ & Access │ │& Resource│ │ Domain   │ │Generator │          │
│  │  :8001   │ │  :8002   │ │  :8003   │ │  :8004   │          │
│  └────┬─────┘ └────┬─────┘ └────┬─────┘ └────┬─────┘          │
│       │             │             │             │                │
│  ┌────┴─────┐ ┌────┴─────┐ ┌────┴─────┐ ┌────┴─────┐          │
│  │Deployment│ │Guardrail │ │Observ-   │ │ Audit &  │          │
│  │  :8005   │ │  :8006   │ │ability   │ │Governance│          │
│  │          │ │          │ │  :8007   │ │  :8008   │          │
│  └──────────┘ └──────────┘ └──────────┘ └──────────┘          │
│       │                                                          │
│  ┌────┴──────────────────────────────────────────────────┐      │
│  │            HARNESS ORCHESTRATION LAYER                 │      │
│  │  Policy Gate │ Eval Pipeline │ Budget Enforcement      │      │
│  └────────────────────────┬──────────────────────────────┘      │
└───────────────────────────┼──────────────────────────────────────┘
                            │
┌───────────────────────────┼──────────────────────────────────────┐
│  DATA PLANE (AWS Bedrock AgentCore)                              │
│  Runtime │ Gateway │ Policy (Cedar) │ Memory │ Identity │ Evals  │
└──────────────────────────────────────────────────────────────────┘
```

## Service Details

### 1. Identity & Access Service (Port 8001)

**Schema**: `identity`

**Responsibilities:**
- User authentication via Cognito SSO (dev mode: X-Dev-User-Id header)
- 4-role RBAC: superadmin (level 0), dept_admin (1), user (2), readonly (3)
- Permission engine: `resource:action` format, checked via `require_write_permission()`
- Quota management: role-based templates + per-user overrides
- Department management with admin assignment
- User lifecycle (create, suspend with 48h expiry, deactivate)

**Key Tables:**
- `identity.users` — cognito_sub, email, department, role_id, status
- `identity.roles` — name, level, permissions JSONB array, quota_template_id
- `identity.quota_templates` — max_workspaces, max_agents, monthly_token_limit
- `identity.departments` — name, admin assignment

**Internal API** (used by other services):
- `POST /api/v1/internal/authorize` — permission check
- `POST /api/v1/internal/quota/check` — quota validation
- `POST /api/v1/internal/quota/consume` — atomic quota decrement

### 2. Credential & Resource Service (Port 8002)

**Schema**: `credentials`

**Responsibilities:**
- AWS credential storage (base64 encoded, KMS envelope encryption planned)
- Resource discovery: 13 AWS service scanners using stored credentials or ECS task role
- Bedrock model catalog: live `list_foundation_models()` with static fallback
- Results cached in Redis (5-min TTL)

**Scanners**: S3, Bedrock Models/KBs/Agents/Guardrails, DynamoDB, Lambda, SQS, EC2, ECS clusters+services, RDS instances+clusters, OpenSearch

**Resource shape**: Each resource has `resource_type`, `category` (LLM/Storage/Database/Compute/Security/Messaging), `subcategory` (provider for LLMs, service for compute), `name`, `arn`, `region`, `summary`, `details`.

### 3. Core Domain Service (Port 8003)

**Schemas**: `agents`, `skills`, `mobs`, `workspaces`, `data_sources`

**Responsibilities:**
- Agent CRUD with 12 templates (Data Analyst, Software Engineer, etc.)
- Skill registry with versioning, approval workflow, department-scoped marketplace
- MOB (Multi-Agent Organization Block) team composition and topology
- Workspace management with MOB/KB/Data Source/credential bindings
- Data Sources: reusable bindings to leaf AWS resources (S3 prefix, DynamoDB table, Bedrock KB, RDS database, OpenSearch index)

**MOB Topologies**: serial_pipeline, parallel, supervisor_executor, custom

**Key Pattern**: All CRUD uses raw SQL with `text()` for explicit schema-qualified queries. Ownership enforced at service layer.

### 4. System Generator Service (Port 8004)

**Schema**: `generator`

**Responsibilities:**
- Expert Agent powered by Strands SDK + Claude on Bedrock
- Multi-turn session management with PostgreSQL persistence
- SSE streaming for real-time chat responses
- Proposal generation: system architecture, orchestration plan, resource estimate
- Memory system: automatic extraction every 3rd turn
- Guardrail enforcement: input checked before Bedrock, output checked after
- Token budget tracking: per-session limits with pause/extend

**SSE Events**: `chunk` (text), `proposal` (system design), `guardrail_blocked` (safety violation), `budget` (token usage), `done` (completion), `error` (failure)

**Tools**: scan_workspace_resources, list_available_agents, list_available_mobs, list_available_skills, estimate_system_cost

### 5. Deployment Service (Port 8005)

**Schema**: `deployments`

**Responsibilities:**
- 8-step AgentCore build pipeline: validate_and_scan → configure_identity → configure_gateway → configure_policy → bind_resources → package → deploy → post_deploy
- Pre-deploy eval gate: 10 safety probes + config validation
- Emergency stop: `stop_runtime_session()` on AgentCore
- Resource mappings tracked in `harness.agentcore_resource_mappings`

**Eval Gate**: Safety probes run prompt injection attacks against guardrail service. Config check validates workspace has MOBs and confirmed proposal. All results stored in `harness.eval_runs`.

### 6. Guardrail Service (Port 8006)

**Schema**: `guardrails`

**Responsibilities:**
- Two-layer content evaluation: local regex engine + Bedrock Guardrails API
- Guardrail CRUD with structured Bedrock policy types
- Bedrock sync: creates/updates guardrails in AWS Bedrock with versioning
- Violation recording and audit trail
- Mandatory organization-wide guardrails (enforced by global admin)

**Bedrock Policy Types:**
- Content Filters — 6 harm categories (SEXUAL, VIOLENCE, HATE, INSULTS, MISCONDUCT, PROMPT_ATTACK) with 4 strength levels
- Denied Topics — Custom topics with semantic matching (name, definition, examples)
- Word Filters — Managed profanity lists + custom blocked words
- Sensitive Information — 30 PII entity types with Block/Anonymize actions
- Contextual Grounding — Grounding and relevance threshold sliders

**Visibility Rules:**
- Global admin: sees all guardrails (synced and unsynced)
- Dept admin + users: only see Bedrock-synced (effective) guardrails

### 7. Observability Service (Port 8007)

**Schema**: `observability`

**Responsibilities:**
- Metrics ingestion from deployed agents (latency, error_rate, throughput, availability)
- Composite health scoring (weighted: latency 0.25, errors 0.30, throughput 0.20, availability 0.25)
- Alert definitions with threshold triggers
- Notification routing (email, webhook, in-app)

### 8. Audit & Governance Service (Port 8008)

**Schema**: `governance`

**Responsibilities:**
- Append-only audit event store with role-scoped visibility
- Mandatory events: authentication, credential changes, policy denials (never disabled)
- Cost attribution chain: invocation → agent → MOB → workspace → user → department → org
- Compliance scoring (EXCELLENT/GOOD/NEEDS_IMPROVEMENT/HIGH_RISK)
- Department resource authorization (global catalog → department selections)
- Security scanning with findings severity levels

## Shared Packages

### a2tw_common
- `auth.py` — `resolve_user_from_headers()` for dev auth
- `permissions.py` — `require_write_permission()` RBAC enforcement
- `ownership.py` — `verify_ownership()` resource ownership checks
- `audit.py` — `AuditLogger.log()` structured audit events
- `clients/aws/` — 9 AgentCore client wrappers (Runtime, Gateway, Policy, Memory, Identity, Registry, Evaluations, BedrockGuardrails, BedrockModels)

### a2tw_dal
- `BaseRepository[T]` — generic CRUD
- `CachedRepository[T]` — cache-aside with Redis (60s TTL)
- `DynamoManager` — async DynamoDB wrapper with retry logic
- 15 typed DynamoDB repositories

## Database Architecture

Single Aurora cluster with schema-per-service isolation:

```
identity      → users, roles, quota_templates, departments
agents        → agents, agent_harnesses, agent_skill_bindings, agent_templates
skills        → skills, skill_versions, skill_approvals
mobs          → mobs, mob_members, mob_knowledge_bases, mob_mcp_servers
workspaces    → workspaces, workspace_mobs, workspace_knowledge_bases, workspace_credentials
data_sources  → data_sources, mob_data_sources, workspace_data_sources
generator     → expert_agent_configs, generation_sessions, system_proposals, agent_memories
guardrails    → guardrail_configs, agent_guardrail_bindings, guardrail_violations
governance    → authorized_resources, department_resource_selections, audit_events
deployments   → deployments
harness       → cedar_policies, tool_call_decisions, eval_runs, eval_results, eval_tasks,
                session_budgets, agent_checkpoints, bedrock_guardrail_mappings,
                agentcore_resource_mappings
```

## Inter-Service Communication

All services communicate via HTTP REST through the ALB. Internal auth uses `X-Dev-User-Id` header (production: Cognito JWT forwarding).

```
Frontend → ALB (path-based routing) → Service
Service → ALB → Other Service (via httpx with X-Dev-User-Id)
Service → AWS APIs (boto3 with ECS task role)
```
