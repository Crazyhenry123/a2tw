# 03 — Data model

Authoritative at the moment of writing; the source of truth is `scripts/migrations/*.sql` in numerical order plus the named migrations.

## Where data lives

A2TW uses three data stores:

| Store | Purpose | Examples |
|-------|---------|----------|
| **Aurora PostgreSQL Serverless v2** | Primary transactional store. Schema-per-service. | Users, agents, workspaces, proposals, deployments, audit events. |
| **ElastiCache Redis** | Caches, SSE fan-out, lightweight queues. | RBAC permissions (60 s TTL), resource discovery (5 min TTL), catalog tiers, `a2tw:repair_jobs:queue`. |
| **DynamoDB** | High-write session data, artifacts, notifications. | Expert Agent session state, tool-coding session messages, notification feed. |

## Schema-per-service policy

Every service owns its own PostgreSQL schema. No service reads another service's tables directly — cross-service data goes through HTTP APIs.

```
identity      → users, roles, quota_templates, user_quota_overrides,
                departments
credentials   → credential_profiles, runtime_roles
agents        → agents, agent_harnesses, agent_skill_bindings,
                agent_tool_bindings, agent_templates
skills        → skills, skill_versions, skill_approvals
tools         → tools, tool_versions, tool_approvals,
                tool_code_artifacts, tool_lambda_deployments,
                tool_coding_sessions, tool_coding_messages,
                tool_test_runs
mobs          → mobs, mob_members, mob_knowledge_bases,
                mob_mcp_servers, mob_tools, mob_data_sources,
                mob_executions, mob_execution_steps
workspaces    → workspaces, workspace_mobs, workspace_knowledge_bases,
                workspace_credentials, workspace_data_sources
knowledge     → knowledge_bases, kb_data_sources,
                kb_bedrock_ingestion_jobs,
                department_knowledge_bases
data_sources  → data_sources
generator     → expert_agent_configs, generation_sessions,
                system_proposals, agent_memories
guardrails    → guardrail_configs, agent_guardrail_bindings,
                guardrail_violations
governance    → authorized_resources, department_resource_selections,
                department_gateways, department_mcp_selections,
                department_skill_selections, department_tools,
                dept_tool_approval_requests, dept_tool_removal_audit,
                package_escalations, audit_events
deployments   → deployments, deployment_events,
                deployment_packages, package_verifications,
                repair_jobs
observability → metrics, alerts, notifications
harness       → cedar_policies, tool_call_decisions,
                eval_runs, eval_results, eval_tasks,
                session_budgets, agent_checkpoints,
                bedrock_guardrail_mappings,
                agentcore_resource_mappings
```

`init-schemas.sql` creates all 14 schemas up front so migrations can reference cross-schema FKs without ordering pain.

## Core entity relationships

```
       departments ──owns──┐
             │             │
         users ────────────┤
           │               │
           │ created_by    │ dept_id
           ▼               ▼
      workspaces ──has──▶ workspace_mobs ──▶ mobs
           │                                   │
           │                                   │ members
           │                                   ▼
           │                                 agents ──▶ skills
           │                                   │   ──▶ tools
           │                                   └──▶ guardrails (binding)
           │
           ▼
      data_sources ◀── mob_data_sources / workspace_data_sources
      knowledge_bases ◀── mob_knowledge_bases /
                          workspace_knowledge_bases
           │
           ▼
      generator.system_proposals ──▶ deployment_packages
                                           │
                                           ▼
                                    deployments
                                           │
                                           ├──▶ deployment_events
                                           ├──▶ package_verifications
                                           └──▶ repair_jobs
```

Cross-schema FKs exist (e.g. `workspaces.workspace_mobs.mob_id → mobs.mobs.id`). Migrations guard this with `IF NOT EXISTS` and defer constraint creation to a follow-up migration if the target schema was written later (see `017_deployment_packages_constraints.sql`).

## Migrations

### Policy

1. **Files live at** `scripts/migrations/NNN_*.sql` (numbered) or `add_*.sql` / `fix_*.sql` (named, legacy).
2. **Migrations are idempotent** — `CREATE TABLE IF NOT EXISTS`, `ADD COLUMN IF NOT EXISTS`, guards on triggers.
3. **They are run by** `scripts/deploy/03-migrate-db.sh`, which execs `scripts/run_migration.py` in a one-off ECS Fargate task against the Aurora cluster. Do not run migrations from your laptop in prod.
4. **No rollback** — forward-only. If a migration is wrong, write the next migration to correct it.
5. **Do not write to a schema you do not own from another service.** If you need data from another schema, call the owning service's HTTP API.

### Inventory (chronological)

Numbered migrations:

| # | File | Purpose |
|---|------|---------|
| 001 | `001_audit_events.sql` | `governance.audit_events` replaces mock data. |
| 002 | `002_guardrail_bindings.sql` | `guardrails.agent_guardrail_bindings` — mandatory-guardrail enforcement. |
| 003 | `003_suspension_expiry.sql` | `identity.users` — time-limited suspension columns. |
| 004 | `004_departments_table.sql` | `identity.departments` as first-class entity + FK from users. |
| 005 | `005_skill_approval_scope.sql` | Two-tier skill approval (department vs platform). |
| 006 | `006_catalog_category.sql` | `governance.authorized_resources.category` column. |
| 007 | `007_harness_schema.sql` | Creates `harness` schema + 9 tables (cedar, tool_call, evals, budgets, checkpoints, mappings). |
| 008 | `008_data_sources.sql` | Creates `data_sources` schema + join tables. |
| 009 | `009_mob_executions.sql` | MOB execution tracking. |
| 010 | `010_instructions.sql` | `mobs` / `data_sources` — add `instructions` columns for behavioral guidance. |
| 011 | `011_skill_binding_varchar.sql` | `agents.agent_skill_bindings.skill_id` UUID → VARCHAR (mixed sources). |
| 012 | `012_tools_schema.sql` | Creates `tools` schema + base tables. |
| 013 | `013_tools_and_bindings.sql` | `agents.agent_tool_bindings` + `mobs.mob_tools`. |
| 014 | `014_authorized_resources_metadata.sql` | `governance.authorized_resources.source_metadata` JSONB. |
| 015 | `015_backfill_departments.sql` | Backfill after seed data loaded. |
| 016 | `016_deployment_packages.sql` | **Deployment packages** — versioned, reviewable artifacts from confirmed proposals. |
| 017 | `017_deployment_packages_constraints.sql` | FKs + covering index + manifest-size CHECK. |
| 018 | `018_fix_agent_memories_trigger.sql` | Drops a broken `updated_at` trigger. |
| 019 | `019_deployment_events.sql` | `deployments.deployment_events` + checkpoint/retry cols. |
| 020 | `020_dept_admin_workstation.sql` | **464-line migration.** Dept admin workstation: `knowledge.*` + `tools.*` tables. |
| 021 | `021_runtime_roles.sql` | `credentials.runtime_roles` — IAM role ARNs for runtime assumption. |
| 022 | `022_department_gateway_and_tools.sql` | `governance.department_gateways` + dept MCP/skill/tool selections + approval workflow. |
| 023 | `023_package_build_failed_status.sql` | `deployments.deployment_packages` — add `build_failed` status. |
| 024 | `024_one_package_per_proposal.sql` | Drops duplicates + adds UNIQUE constraint. |
| 025 | `025_remove_seeded_guardrails.sql` | Removes demo guardrails (admin-authored-only policy). |
| 026 | `026_package_verifications.sql` | Sandboxed-verifier probe results. |
| 027 | `027_package_escalations.sql` | Repair-agent escalations with partial unique index. |

Named legacy migrations (pre-numbering):

| File | Purpose |
|------|---------|
| `add_credential_profiles_table.sql` | `credentials.credential_profiles` — encrypted AWS creds. |
| `add_repair_jobs_table.sql` | `deployments.repair_jobs` — repair expert-agent loop tracking. |
| `add_user_quota_overrides.sql` | `identity.user_quota_overrides` — per-user quota overrides. |
| `add_workspace_credentials.sql` | `workspaces.workspace_credentials`. |
| `add_workspace_kb_and_mob_mcp.sql` | `workspaces.workspace_knowledge_bases` + `mobs.mob_mcp_servers`. |
| `fix_test_user_display_names.sql` | One-off data fix. |

## Access patterns to memorize

### Raw SQL with `text()`

CRUD in core-domain uses SQLAlchemy's `text()` with explicit schema-qualified queries. **Reason:** keeps cross-schema joins obvious, avoids the ORM-hides-the-JOIN trap.

```python
await session.execute(
    text("SELECT id, name FROM agents.agents WHERE owner_id = :uid"),
    {"uid": user_id}
)
```

### Always roll back on exception

Every `try/except` around `session.execute` **must** call `await session.rollback()` before re-raising or handling. asyncpg leaves the transaction poisoned otherwise and the next query 500s. This is documented in the memory note `project_asyncpg_rollback_pattern.md` and bit us enough times that it's now a review-gate rule.

```python
try:
    await session.execute(...)
except SomeError:
    await session.rollback()   # ← required
    raise
```

### Redis cache-aside with 60 s TTL

`a2tw_dal.cache.CachedRepository[T]` wraps a `BaseRepository[T]` and does cache-aside. Default TTL 60 s. Use it for RBAC permission lookups, resource catalog reads — anywhere the write rate is low and read latency matters.

### DynamoDB for session state

`a2tw_dal.dynamo` has 15 typed repositories. High-write session and artifact data lives here to keep Aurora small. Retry logic is built into `DynamoManager`.

## Seed data

`scripts/seed-demo-data.sql` creates:

- 3 departments (Engineering, Analytics, Operations).
- 50 users split 20/16/14 across departments.
- 4 roles (superadmin, dept_admin, user, readonly).
- 65 agents, plus MOBs and workspaces scoped per department.

The mock skills have been removed (migration `purge-mock-catalog.sql` and seed cleanup) because real skills come from the SKILL.md registry at runtime.

## Gotchas

- **Schema-qualify everything.** `SELECT * FROM users` will hit your `search_path` default and may not be the schema you expect. Always `SELECT * FROM identity.users`.
- **The `harness` schema is shared.** Guardrail service, deployment service, and system-generator all write to it. Co-ordinate schema changes across those three owners.
- **The `governance` schema is shared too.** Core-domain writes catalog/selection tables; audit-governance writes audit events and package escalations.
- **Migration 024 dropped duplicates.** If you cloned the DB before that migration you had multiple packages per proposal. Don't code against that possibility anymore.
- **Demo guardrails were removed (migration 025).** If you see code that expects them, it's stale — delete it.
- **Skill IDs are VARCHAR now (migration 011).** Don't assume UUID.
