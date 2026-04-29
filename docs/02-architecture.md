# 02 — Architecture

This doc describes the **current state** of the A2TW control plane — 8 FastAPI services, 4 frontend packages, the infrastructure CDK stacks, and the shared Python packages. If something in here conflicts with the code, the code wins and this doc is stale (fix it in your PR).

## Physical topology

```
                    ┌──────────────────────────┐
                    │  CloudFront + S3 (SPA)   │
                    │  user-portal, admin-portal│
                    └──────────────┬───────────┘
                                   │
                            HTTPS  │
                                   ▼
                    ┌──────────────────────────┐
                    │   ALB (path-based rules) │
                    │   /health (priority 5)   │
                    │   /api/v1/agents*   → core-domain    │
                    │   /api/v1/sessions* → system-generator│
                    │   ...                                │
                    └──────────────┬───────────┘
                                   │
            ┌──────────┬───────────┼──────────┬────────────┐
            ▼          ▼           ▼          ▼            ▼
       ┌────────┐ ┌────────┐  ┌────────┐ ┌────────┐ ┌──────────┐
       │identity│ │credent.│  │core-dom│ │sys-gen │ │deployment│  …
       │  8001  │ │  8002  │  │  8003  │ │  8004  │ │   8005   │
       └────┬───┘ └────┬───┘  └────┬───┘ └───┬────┘ └────┬─────┘
            │          │           │         │           │
            └──────────┴───────────┼─────────┴───────────┘
                                   ▼
         ┌─────────────────────────────────────────────┐
         │  Aurora PostgreSQL Serverless v2            │
         │  (schema-per-service isolation)             │
         │  + ElastiCache Redis (cache, SSE fan-out,   │
         │    Redis queue for package-repair-worker)   │
         │  + DynamoDB (sessions, artifacts)           │
         └─────────────────────────────────────────────┘
                                   ▲
                                   │
         ┌─────────────────────────┴───────────────────┐
         │  AWS Data Plane                             │
         │  Bedrock + AgentCore (Runtime, Gateway,     │
         │    Policy, Memory, Identity, Registry, Evals)│
         │  Invoked via boto3 / 9 client wrappers in    │
         │  packages/a2tw_common/clients/aws/           │
         └─────────────────────────────────────────────┘
```

All services run as **ECS Fargate** tasks behind one **ALB** with path-based routing. One Aurora cluster, one Redis cluster, several DynamoDB tables. Full stack list in `infra/cdk/lib/`.

## The 8 services

Service identity comes from `infra/cdk/config/services.ts`. That file is the single source of truth for service name (hyphen form: ECS/ECR/logs), source directory (underscore form: matches `services/<dir>/`), port, ALB path patterns, and priority.

### 1. identity — port 8001

**Entry**: `services/identity/app/main.py`
**Schema**: `identity`
**ALB paths**: `/api/v1/auth*`, `/profile*`, `/admin*`, `/dept*`, `/internal*`, `/users*`, `/departments*`, `/quotas*`

**Routers** (`services/identity/app/routers/`):
- `auth.py` — login / resolve current user (dev mode: `X-Dev-User-Id` header).
- `profile.py` — self-serve profile read/update.
- `admin_users.py`, `admin_roles.py`, `admin_quotas.py`, `admin_departments.py` — global-admin CRUD.
- `dept_admin.py` — dept-admin scoped user & quota-override management.
- `internal.py` — service-to-service: `/authorize`, `/quota/check`, `/quota/consume`.
- `user_resources.py` — resources the current user is entitled to see.

**Services** (`services/identity/app/services/`):
- `auth_service.py`, `authorization_service.py`, `role_service.py`, `user_service.py`, `quota_service.py`, `suspension_reactivator.py`.

**Background task**: `suspension_reactivator.py` runs on a 30 s loop inside the lifespan, auto-reactivating users whose 48 h suspension expired (see `services/identity/app/main.py:37-41`).

### 2. credential — port 8002

**Entry**: `services/credential/app/main.py`
**Schema**: `credentials`
**ALB paths**: `/api/v1/credentials*`, `/resources*`, `/bedrock*`

**Routers**:
- `credentials.py` — AWS credential profile CRUD (encrypted).
- `resources.py` — Resource discovery across 13 AWS scanners.
- `bedrock.py` — Live Bedrock model catalog.
- `mcp_servers.py` — MCP server tiered catalog (SSE live-search on thin tier).
- `skill_catalog.py` — Skill tiered catalog (SSE live-search).
- `runtime_roles.py` — BYO vs scoped-template IAM role arns.

**Notable**: two-tier Redis cache (hot + on-demand 24 h TTL), `catalog_pins.yaml` for scenario-critical items, promotion counter (≥3 selections → hot tier).

### 3. core-domain — port 8003 (source dir: `core_domain`)

**Entry**: `services/core_domain/app/main.py`
**Schemas**: `agents`, `skills`, `mobs`, `workspaces`, `data_sources`, `tools`, `knowledge`, parts of `governance`
**ALB priority**: **6** (intentionally higher than identity's 10 — see the comment in `services.ts:46-49`; dept/admin tool paths must beat identity's catch-all `/dept*` and `/admin*`).

**Routers**:
- `agents.py`, `agent_templates.py`, `skills.py`, `tools.py`, `mobs.py`, `workspaces.py`, `data_sources.py` — core CRUD.
- `mcp_servers.py` — proxy to catalog + MOB binding.
- `kb_build.py` — Bedrock KB authoring flow (dept admin).
- `dept_tools.py` — dept-admin tool authoring (Tool Studio).
- `admin_approvals.py` — global-admin skill/tool approval queue.

**Services**: `mob_orchestrator.py`, `agent_template_engine.py`, `dept_gateway_manager.py`, `dept_tool_scanner.py`, `kb_build_service.py`, `kendra_service.py`, `message_bus.py`, `smart_prompt_generator.py`, `workspace_readiness.py`, plus one service module per router.

**Notable**: biggest service by router count and the one most likely to need splitting. Holds both *resource definition* and *resource composition* concerns.

### 4. system-generator — port 8004 (source dir: `system_generator`)

**Entry**: `services/system_generator/app/main.py`
**Schema**: `generator`
**ALB paths**: `/api/v1/sessions*`, `/proposals*`, `/memory*`, `/generator*`, `/tool-coder*`

**Routers**: `sessions.py` (SSE chat), `proposals.py`, `memory.py`, `tool_coder.py`.

**Key services**:
- `expert_agent_engine.py` + `expert_engine/` — the Expert Agent implementation (Strands SDK + Claude on Bedrock).
- `coding_agent_engine.py` — the Tool Studio coding agent.
- `proposal_builder.py`, `proposal_scanner.py` — proposal generation and pre-deploy scan.
- `bedrock_client.py` — wraps Converse API calls.
- `guardrail_checker.py` — calls guardrail service before/after every LLM turn.
- `budget_tracker.py` — session-budget enforcement.
- `memory_manager.py`, `multilevel_memory.py` — every-3rd-turn extraction + multi-level memory.
- `harness_runtime.py` — harness hooks (policy, budget).
- `agent_tools.py` — tool definitions exposed to the Expert Agent.

**Background task**: `package-repair-worker` launched in the lifespan at `services/system_generator/app/main.py:42-52` (`app/services/expert_engine/worker.py`). One worker per pod consumes from the Redis queue `a2tw:repair_jobs:queue`.

### 5. deployment — port 8005

**Entry**: `services/deployment/app/main.py`
**Schema**: `deployments` (+ writes to `harness`)
**ALB paths**: `/api/v1/deployments*`, `/versions*`, `/operations*`, `/packages*`, `/tool-deploy*`, `/tool-playground*`

**Routers**: `deployments.py`, `packages.py`, `operations.py`, `tool_lambda.py`, `tool_playground.py`.

**Key services**:
- `build_orchestrator.py` — the 8-step AgentCore build pipeline.
- `agent_packager.py`, `package_builder.py` — build a versioned deployment package from a confirmed proposal.
- `package_verifier.py` — sandboxed 6-probe verifier (Phase 5).
- `code_validator.py` — code-shape check on the packaged artifact.
- `eval_runner.py` — eval gate (safety probes, config check, grounding).
- `runtime_invoker.py` — AgentCore Runtime invocation wrapper.
- `tool_lambda_builder.py` — CodeBuild-per-tool Lambda deploy pipeline.
- `tool_playground.py` — synchronous Lambda invoke + log-tail parsing.
- `event_emitter.py` — deployment-events SSE producer.
- `framework_adapters.py`, `template_engine.py`, `render_context.py` — package generation templates.
- `skill_resolver.py` — resolves skill IDs (mixed sources: legacy UUID + Anthropic SKILL.md + ECC).

### 6. guardrail — port 8006

**Entry**: `services/guardrail/app/main.py`
**Schema**: `guardrails` (+ reads/writes `harness.bedrock_guardrail_mappings`, `harness.cedar_policies`, `harness.tool_call_decisions`)
**ALB paths**: `/api/v1/guardrails*`, `/evaluations*`

**Routers**: `guardrails.py`, `evaluation.py`, `cedar_policies.py`, `policy_gate.py`, `governance.py`.

**Key services**: `content_evaluator.py`, `local_rule_engine.py`, `guardrail_service.py`, `cedar_compiler.py`, `policy_gate.py`.

### 7. observability — port 8007

**Entry**: `services/observability/app/main.py`
**Schema**: `observability`
**ALB paths**: `/api/v1/metrics*`, `/alerts*`, `/notifications*`, `/health-scores*`, `/monitoring*`

**Routers**: `metrics.py`, `monitoring.py`, `notifications.py`.

**Key services**:
- `agentcore_metrics.py`, `agentcore_logs.py`, `agentcore_runtime_status.py` — pull from AgentCore APIs.
- `deployment_lookup.py` — A2TW ↔ AgentCore resource cross-lookup.
- `metric_aggregator.py` — composite health score.
- `notification_store.py` — DynamoDB-backed notification feed.

### 8. audit-governance — port 8008 (source dir: `audit_governance`)

**Entry**: `services/audit_governance/app/main.py`
**Schema**: `governance` (shared with core-domain — governance schema is read-heavy there, write-heavy here)
**ALB paths**: `/api/v1/audit*`, `/usage*`, `/security*`, `/cost*`, `/compliance*`, `/permission-requests*`, `/package-escalations*`

**Routers**: `audit.py`, `usage.py`, `cost.py`, `compliance.py`, `permission_requests.py`, `package_escalations.py`.

**Key services**: `audit_query.py`, `cost_tracker.py`, `usage_analytics.py`, `compliance_calculator.py`.

## Inter-service communication

All services talk to each other over **HTTP through the ALB** (not through a service mesh, not through a message bus). Internal calls carry `X-Dev-User-Id` in dev; production will forward Cognito JWT.

Patterns you'll see:

- `deployment → guardrail` at `/evaluations` — eval gate runs probes through guardrail service.
- `system-generator → guardrail` at `/evaluations` — every LLM turn.
- `system-generator → credential` at `/resources` — Expert Agent's `scan_workspace_resources` tool.
- `any service → identity` at `/internal/authorize` — RBAC check (cached 60 s in Redis).
- `any service → identity` at `/internal/quota/check` + `/quota/consume` — quota enforcement.

One exception: `core_domain/services/message_bus.py` is an in-process async bus for domain events within core-domain (workspace readiness recompute, etc.). It is not a cross-service bus.

## Frontend

Three workspace packages (`frontend/packages/`), all Vite + React + TypeScript:

| Package | Purpose |
|---------|---------|
| `user-portal` | End-user SPA — 27 feature dirs covering assistants, proposals, workspaces, deployments, logs, monitoring, profile, etc. |
| `admin-portal` | Global-admin SPA — 13 feature dirs for RBAC, quotas, audit, cost, security, permissions, skills, usage. |
| `api-client` | Typed fetch client + 30 React Query hooks (`useAgents`, `useExpertAgent`, `useDeploymentEvents`, `useCatalogSearchStream`, etc.) shared across both portals. |
| `design-system` | Shared tokens, themes, layouts, primitives (`EmptyState`, `PageHeader`, `ResourceMultiSelect`, `StatusBadge`). |

The SPAs are built and uploaded to an S3 bucket behind CloudFront; CloudFront does SPA routing via a function that rewrites non-existent paths to `/index.html`.

## Shared Python packages

Under `packages/`, installed in each service as editable dependencies.

### a2tw_common

Cross-cutting utilities used by every service. Notable modules:
- `app_factory.py` — `create_engine_with_defaults()`, `setup_app_middleware()`.
- `auth.py` — `resolve_user_from_headers()` for dev auth.
- `permissions.py` — `require_write_permission()` RBAC enforcement.
- `ownership.py` — `verify_ownership()` resource ownership check.
- `audit.py` — `AuditLogger.log()` structured audit events.
- `dept_scope.py`, `resource_auth.py` — dept-scoping helpers for multi-tenant routers.
- `quota.py` — quota-consume helper that calls identity-internal.
- `aws_arn_guard.py` — validates ARN ownership (confused-deputy guard).
- `clients/aws/` — **9 AgentCore client wrappers** (Runtime, Gateway, Policy, Memory, Identity, Registry, Evaluations, BedrockGuardrails, BedrockModels).
- `events/` — event schemas shared between producers and consumers.
- `middleware/` — request-id, error envelope, auth header normalization.
- `skill_frontmatter.py` — SKILL.md frontmatter parsing/validation.

### a2tw_dal

Data access layer. Notable modules:
- `base.py` — `BaseRepository[T]` generic CRUD.
- `cache/` — `CachedRepository[T]` with Redis cache-aside (60 s TTL).
- `connection.py` — async engine factory.
- `dynamo/` — async DynamoDB wrapper with retry logic.
- `repositories/` — 15 typed DynamoDB repositories.
- `unit_of_work.py` — unit-of-work pattern for multi-table writes.

### a2tw_runtime

**SDK used inside deployed agent packages**, not by the control plane (important distinction). Modules:
- `gateway/` — AgentCore Gateway wrapper (tool-call mediation).
- `skills/` — skill loading at runtime.
- `observability.py` — structured logging hook.
- `errors.py` — runtime error types.

This package is what the sandboxed verifier and the deployed runtime both import. The stub-module preamble (Phase 5) makes `strands`, `bedrock_agentcore`, and `a2tw_runtime` importable in the air-gapped Code Interpreter sandbox via `sitecustomize.py` + `PYTHONPATH`.

## Infrastructure

`infra/cdk/lib/` has 8 stacks, deployed in dependency order by `scripts/deploy/01-bootstrap.sh`:

| Stack | Provisions |
|-------|------------|
| `networking-stack.ts` | VPC (create or import), public/private/isolated subnets, NAT |
| `security-stack.ts` | KMS keys, IAM roles, security groups |
| `database-stack.ts` | Aurora PostgreSQL cluster, ElastiCache Redis, DynamoDB tables, Secrets Manager |
| `ecr-stack.ts` | ECR repositories (one per service) |
| `codebuild-stack.ts` | CodeBuild project (build + push Docker images) |
| `ecs-stack.ts` | ECS Fargate cluster, task defs, ALB, listener rules, task roles |
| `frontend-stack.ts` | S3 bucket, CloudFront distribution, origin-request policies |
| `monitoring-stack.ts` | CloudWatch dashboards, alarms, log groups |

**ALB routing quirk**: identity owns `/dept*` and `/admin*` as catch-all patterns at priority 10, but core-domain owns narrower `/dept/gateway*`, `/dept/tools*`, `/admin/dept-tool-approvals*` at priority 6. Priority 6 wins. If you add a new dept/admin path under core-domain, add it to `services.ts` under core-domain's `pathPatterns`. This is the #1 source of "my route returns 404 from identity instead of my handler" tickets.

## Observability

- Logs: JSON to stdout → CloudWatch Logs (per service log group).
- Metrics: services publish CloudWatch metrics via boto3; the observability service pulls AgentCore metrics and aggregates.
- SSE streams: three different SSE producers — `system-generator /sessions/{id}/stream` (Expert Agent chat), `deployment /deployments/{id}/events` (deploy feed), `credential /mcp-servers/search/stream` + `/skills/search/stream` (catalog live-search). All three authenticate via query-param token fallback for browser EventSource clients.
- Tracing: not yet wired (risk item — see `dev_journal/risk-backlog.md`).

## Where to look

| I want to... | Look at... |
|--------------|------------|
| Add a new API route | Appropriate service under `services/<svc>/app/routers/`, then add the path pattern to `infra/cdk/config/services.ts` and redeploy the ECS stack. |
| Change ALB routing | `infra/cdk/config/services.ts` (priorities + `pathPatterns`), then redeploy the ECS stack. |
| Add an AWS SDK call | A2TW AgentCore wrapper lives in `packages/a2tw_common/clients/aws/` — extend there, not in the service. |
| Add a shared schema | `packages/a2tw_common/schemas.py` or `packages/a2tw_common/events/`. |
| Run a DB migration | Add `scripts/migrations/NNN_*.sql`, then `scripts/deploy/03-migrate-db.sh`. See [03-data-model.md](03-data-model.md). |
| Debug an SSE stream | Check the query-param auth fallback is set (browser EventSource can't send headers). |
| Find why my route 404s | Check ALB listener rules priority order in `services.ts`. A lower-priority rule may be shadowing yours. |
