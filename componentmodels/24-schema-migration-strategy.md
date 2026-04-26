# Schema Migration Ownership & Coordination

## 1. Overview

Agent2TheWorld uses a single Aurora PostgreSQL Serverless v2 cluster with **schema-per-service isolation**. Nine logical schemas share the cluster:

| Schema | Owning Service |
|--------|---------------|
| `identity` | Identity & Access Service (standalone) |
| `agents` | Core Domain Service -- Agent module |
| `skills` | Core Domain Service -- Skill module |
| `mobs` | Core Domain Service -- MOB module |
| `workspaces` | Core Domain Service -- Workspace module |
| `generator` | System Generator Service (standalone) |
| `guardrails` | Guardrail Service (standalone) |
| `knowledge` | Knowledge Base Service (deferred to Phase 2) |
| `governance` | Audit & Governance Service (standalone) |

At launch, the Core Domain Service merges four logical services (Agent, Skill, MOB, Workspace) into a single deployed container (see [00-architecture-overview.md, Section 11](00-architecture-overview.md)). Each module retains its own schema and migration history so that future extraction into independent services requires zero schema restructuring.

Cross-schema references use **UUID columns resolved at the application layer** -- there are no database-level foreign key constraints between schemas.

---

## 2. Schema Ownership Matrix

| Schema | Owner Module | Key Tables | Cross-Schema UUID References (read-only) | Owner |
|--------|-------------|------------|------------------------------------------|-------|
| `identity` | Identity & Access | `users`, `roles`, `quota_templates`, `quota_usage` | None (root schema) | Identity team |
| `agents` | Core Domain / Agent | `agents`, `agent_harness`, `agent_skill_bindings`, `agent_templates` | `identity.users` (via `user_id` UUID) | Core Domain team |
| `skills` | Core Domain / Skill | `skills`, `skill_versions`, `skill_approvals` | `identity.users` (via `submitted_by`, `reviewer_id` UUIDs) | Core Domain team |
| `mobs` | Core Domain / MOB | `mobs`, `mob_members`, `mob_memory_config`, `mob_sandbox_config`, `mob_harness` | `identity.users` (via `user_id`), `agents.agents` (via `agent_id`) | Core Domain team |
| `workspaces` | Core Domain / Workspace | `workspaces`, `workspace_mobs`, `workspace_*_config`, `expert_agent_config` | `identity.users` (via `user_id`), `mobs.mobs` (via `mob_id`) | Core Domain team |
| `generator` | System Generator | `generation_sessions`, `system_proposals` | `workspaces.workspaces` (via `workspace_id`) | Generator team |
| `guardrails` | Guardrail | `guardrail_configs`, `guardrail_templates`, `guardrail_violations` | `identity.users` (via `owner_id`), any entity (via `scope_type` + `owner_id`) | Guardrail team |
| `knowledge` | Knowledge Base | `knowledge_bases` | `identity.users` (via `owner_id`) | Deferred -- Phase 2 |
| `governance` | Audit & Governance | `iam_policy_templates`, `scan_results`, `permission_requests`, `compliance_scores` | `identity.users` (via `user_id`) | Governance team |

**Rule**: Each schema is owned by exactly one module. Only the owner may write DDL migrations. Other modules may read via application-layer API calls -- never via cross-schema SQL queries.

---

## 3. Migration Tooling

### 3.1 Tool Choice

**Alembic** (Python) -- consistent with the FastAPI stack used across all services.

### 3.2 Directory Layout

```
repo-root/
  migrations/
    identity/
      alembic.ini
      env.py
      versions/
        001_initial_tables.py
        002_add_department_to_users.py
    agents/
      alembic.ini
      env.py
      versions/
        001_initial_tables.py
    skills/
      ...
    mobs/
      ...
    workspaces/
      ...
    generator/
      ...
    guardrails/
      ...
    governance/
      ...
```

Each schema directory is a self-contained Alembic environment with its own `env.py`, `alembic.ini`, and `versions/` folder.

### 3.3 Version Tracking

Each schema records its migration state in its own table:

| Schema | Version Table |
|--------|--------------|
| `identity` | `identity.alembic_version` |
| `agents` | `agents.alembic_version` |
| `skills` | `skills.alembic_version` |
| `mobs` | `mobs.alembic_version` |
| `workspaces` | `workspaces.alembic_version` |
| `generator` | `generator.alembic_version` |
| `guardrails` | `guardrails.alembic_version` |
| `governance` | `governance.alembic_version` |

This avoids any version collision and allows each schema to be migrated independently.

### 3.4 Alembic env.py Template

Each `env.py` must:

1. Set `target_metadata` to the SQLAlchemy models for that schema only.
2. Set `version_table` to `alembic_version` (within the schema's search path).
3. Set the PostgreSQL `search_path` to the target schema before running migrations.
4. Use `include_schemas=[<schema_name>]` to prevent Alembic from touching other schemas during autogenerate.

---

## 4. Migration Ordering Rules

### 4.1 Dependency Graph

Schemas must be migrated in topological order based on their cross-schema UUID references:

```
identity          (no dependencies -- always first)
  |
  +-- agents      (references identity.users)
  +-- skills      (references identity.users)
  |
  +-- mobs        (references identity.users, agents.agents)
  |     |
  |     +-- workspaces  (references identity.users, mobs.mobs)
  |           |
  |           +-- generator  (references workspaces.workspaces)
  |
  +-- guardrails  (references identity.users, any entity by UUID)
  +-- governance  (references identity.users)
```

**Concrete order:**

```
1. identity
2. agents, skills          (parallel -- no mutual dependency)
3. mobs                    (depends on agents)
4. workspaces              (depends on mobs)
5. generator               (depends on workspaces)
6. guardrails, governance  (parallel -- only depend on identity)
```

Steps 6 can technically run in parallel with steps 2-5, but the simplified serial order above is safer and fast enough (schema DDL is lightweight).

### 4.2 Core Domain Service Startup

The Core Domain Service runs all four of its schemas in order during container startup:

```python
# core_domain/startup.py
SCHEMA_ORDER = ["agents", "skills", "mobs", "workspaces"]

for schema in SCHEMA_ORDER:
    run_alembic_upgrade(schema, revision="head")
```

This runs **after** the Identity & Access Service has completed its own `identity` schema migration (enforced by ECS service dependency or a health-check gate).

### 4.3 Standalone Services

Each standalone service (Identity, Generator, Guardrail, Governance) runs its own single-schema migration on startup:

```python
# e.g., generator/startup.py
run_alembic_upgrade("generator", revision="head")
```

---

## 5. Coordination Rules

### 5.1 Backward Compatibility

Every migration must be **backward-compatible** with the currently deployed application code. This means:

- **No column drops** while any running code still references the column.
- **No column renames** without an alias period.
- **No NOT NULL additions** to existing columns without a default value.
- **No type changes** that break existing queries.

### 5.2 Breaking Changes: Two-Step Process

If a migration would break the currently running application, split it across two releases:

| Release | Migration Step | Application Step |
|---------|---------------|-----------------|
| Release N | Add new column/table | Deploy code that writes to both old and new, reads from new (with fallback to old) |
| Release N+1 | Drop old column/table | Deploy code that only uses new |

Example -- renaming `agents.role_type` to `agents.agent_role`:

1. **Release N migration**: `ALTER TABLE agents.agents ADD COLUMN agent_role VARCHAR; UPDATE agents.agents SET agent_role = role_type;`
2. **Release N app code**: writes to both columns, reads from `agent_role`.
3. **Release N+1 migration**: `ALTER TABLE agents.agents DROP COLUMN role_type;`
4. **Release N+1 app code**: only references `agent_role`.

### 5.3 PR Review Requirements

- Every migration file must be reviewed and approved by the **schema owner** (see Section 2).
- Migration PRs must include the schema name in the commit message: `[agents] Add index on agent_skill_bindings.skill_id`.
- Migration PRs must not bundle application logic changes -- keep them in separate commits (or separate PRs for complex changes) so they can be reviewed and rolled back independently.

### 5.4 No Cross-Schema JOINs

Application code must never execute SQL that joins tables across schemas. Data federation between schemas is done via:

1. **Service API calls** (REST/gRPC) for synchronous lookups.
2. **EventBridge events** for asynchronous data propagation.
3. **Materialized UUID references** stored in the local schema (e.g., `mobs.mob_members.agent_id` stores the UUID; the Agent module resolves it via API call when the full Agent record is needed).

### 5.5 Migration Naming Convention

```
<sequence>_<short_description>.py
```

Examples:

```
001_initial_tables.py
002_add_index_agent_skill_bindings.py
003_add_status_enum_to_agents.py
```

Alembic revision IDs are auto-generated hashes. The sequence prefix is a human-readable convenience -- Alembic's `down_revision` chain is the source of truth for ordering.

---

## 6. Local Development

### 6.1 Local Startup Sequence

On `docker-compose up`, the local PostgreSQL container runs all schema migrations in dependency order:

```bash
#!/bin/bash
# scripts/migrate-all.sh

set -e

SCHEMAS=("identity" "agents" "skills" "mobs" "workspaces" "generator" "guardrails" "governance")

for schema in "${SCHEMAS[@]}"; do
  echo "Migrating schema: $schema"
  cd "migrations/$schema"
  alembic upgrade head
  cd ../..
done

echo "All schemas migrated."
```

### 6.2 Seed Data

Each schema has a seed script at `migrations/<schema>/seed.py` that populates development data:

| Schema | Seed Data |
|--------|-----------|
| `identity` | Default admin user, standard roles (Admin, Developer, Viewer), quota templates |
| `agents` | 2-3 sample agents with harness configs |
| `skills` | 3-4 sample skills with version history |
| `mobs` | 1 sample MOB with 2 agent members |
| `workspaces` | 1 sample workspace with MOB binding and configs |
| `generator` | 1 sample generation session and proposal |
| `guardrails` | Default guardrail templates (mandatory and optional) |
| `governance` | Sample IAM policy templates |

Run seeds after migration:

```bash
# scripts/seed-all.sh
for schema in identity agents skills mobs workspaces generator guardrails governance; do
  python "migrations/$schema/seed.py"
done
```

### 6.3 Reset

To wipe and rebuild locally:

```bash
# scripts/reset-db.sh
dropdb a2tw_local && createdb a2tw_local
bash scripts/migrate-all.sh
bash scripts/seed-all.sh
```

---

## 7. Schema Diagram

Simplified view showing schema boundaries and cross-schema UUID references.

```
┌─────────────────────────────────────────────────────────────────────┐
│                        Aurora PostgreSQL Cluster                     │
│                                                                     │
│  ┌─────────────────────────────────────────────────────────────┐   │
│  │  SCHEMA: identity                                           │   │
│  │  ┌──────────┐  ┌──────────┐  ┌──────────────┐              │   │
│  │  │  users   │  │  roles   │  │quota_templates│              │   │
│  │  │          │  │          │  │              │              │   │
│  │  │  id (PK) │←─│  id (PK) │  │  id (PK)    │              │   │
│  │  │  role_id │  │  name    │  │  role_id    │              │   │
│  │  │  email   │  │  level   │  └──────────────┘              │   │
│  │  └────┬─────┘  └──────────┘                                │   │
│  └───────┼─────────────────────────────────────────────────────┘   │
│          │ user_id (UUID, app-layer resolution)                     │
│          │                                                          │
│  ┌───────┼──────────────────────────────────────────────────────┐  │
│  │  SCHEMA: agents                      SCHEMA: skills          │  │
│  │  ┌──────────┐  ┌──────────────┐      ┌──────────┐           │  │
│  │  │  agents  │←→│agent_skill_  │      │  skills  │           │  │
│  │  │          │  │  bindings    │─────→│          │           │  │
│  │  │  id (PK) │  │              │      │  id (PK) │           │  │
│  │  │ ·user_id │  └──────────────┘      │ ·user_id │           │  │
│  │  │  name    │  ┌──────────────┐      ├──────────┤           │  │
│  │  │  status  │  │agent_harness │      │skill_    │           │  │
│  │  └────┬─────┘  │              │      │versions  │           │  │
│  │       │        │  agent_id(PK)│      ├──────────┤           │  │
│  │       │        └──────────────┘      │skill_    │           │  │
│  │       │                              │approvals │           │  │
│  │       │                              └──────────┘           │  │
│  └───────┼──────────────────────────────────────────────────────┘  │
│          │ agent_id (UUID)                                          │
│          │                                                          │
│  ┌───────┼──────────────────────────────────────────────────────┐  │
│  │  SCHEMA: mobs                                                │  │
│  │  ┌──────────┐  ┌──────────────┐  ┌──────────────┐           │  │
│  │  │   mobs   │←─│ mob_members  │  │mob_memory_   │           │  │
│  │  │          │  │              │  │  config      │           │  │
│  │  │  id (PK) │  │ ·agent_id   │  ├──────────────┤           │  │
│  │  │ ·user_id │  │  role_in_mob│  │mob_sandbox_  │           │  │
│  │  │  topology│  └──────────────┘  │  config      │           │  │
│  │  └────┬─────┘                    ├──────────────┤           │  │
│  │       │                          │ mob_harness  │           │  │
│  │       │                          └──────────────┘           │  │
│  └───────┼──────────────────────────────────────────────────────┘  │
│          │ mob_id (UUID)                                            │
│          │                                                          │
│  ┌───────┼──────────────────────────────────────────────────────┐  │
│  │  SCHEMA: workspaces                                          │  │
│  │  ┌──────────┐  ┌──────────────┐  ┌──────────────┐           │  │
│  │  │workspaces│←─│workspace_mobs│  │workspace_    │           │  │
│  │  │          │  │              │  │  *_config    │           │  │
│  │  │  id (PK) │  │ ·mob_id     │  ├──────────────┤           │  │
│  │  │ ·user_id │  └──────────────┘  │expert_agent_ │           │  │
│  │  │  name    │                    │  config      │           │  │
│  │  └────┬─────┘                    └──────────────┘           │  │
│  └───────┼──────────────────────────────────────────────────────┘  │
│          │ workspace_id (UUID)                                      │
│          │                                                          │
│  ┌───────┼──────────────────────────────────────────────────────┐  │
│  │  SCHEMA: generator                                           │  │
│  │  ┌──────────────┐  ┌──────────────┐                          │  │
│  │  │ generation_  │  │  system_     │                          │  │
│  │  │  sessions    │  │  proposals   │                          │  │
│  │  │              │  │              │                          │  │
│  │  │ ·workspace_id│  │ ·workspace_id│                          │  │
│  │  └──────────────┘  └──────────────┘                          │  │
│  └──────────────────────────────────────────────────────────────┘  │
│                                                                     │
│  ┌──────────────────────────┐  ┌──────────────────────────────┐    │
│  │  SCHEMA: guardrails      │  │  SCHEMA: governance          │    │
│  │  ┌──────────────┐        │  │  ┌──────────────┐            │    │
│  │  │guardrail_    │        │  │  │iam_policy_   │            │    │
│  │  │  configs     │        │  │  │  templates   │            │    │
│  │  │ ·owner_id    │        │  │  ├──────────────┤            │    │
│  │  ├──────────────┤        │  │  │scan_results  │            │    │
│  │  │guardrail_    │        │  │  ├──────────────┤            │    │
│  │  │  templates   │        │  │  │permission_   │            │    │
│  │  │ ·owner_id    │        │  │  │  requests    │            │    │
│  │  ├──────────────┤        │  │  │ ·user_id     │            │    │
│  │  │guardrail_    │        │  │  ├──────────────┤            │    │
│  │  │  violations  │        │  │  │compliance_   │            │    │
│  │  └──────────────┘        │  │  │  scores      │            │    │
│  └──────────────────────────┘  │  └──────────────┘            │    │
│                                 └──────────────────────────────┘    │
└─────────────────────────────────────────────────────────────────────┘

Legend:
  ·field_name  = cross-schema UUID reference (NO database FK constraint)
  ←─ / ←→      = intra-schema foreign key (real DB constraint)
```

---

## 8. Rollback Strategy

### 8.1 Alembic Downgrade

Every migration must include a working `downgrade()` function. To roll back the most recent migration for a schema:

```bash
cd migrations/<schema>
alembic downgrade -1
```

### 8.2 Rollback Constraints

- Rollbacks that drop newly created columns/tables are safe.
- Rollbacks that re-add dropped columns are **not safe** if data has been lost. This is why Section 5.2 requires the two-step process for destructive changes.
- In production, prefer **forward-fixing** (a new migration that corrects the issue) over downgrading, unless the migration is clearly the root cause and downgrade is clean.

### 8.3 CI Validation

The CI pipeline runs the following for every migration PR:

```
1. alembic upgrade head      (apply all migrations including the new one)
2. alembic downgrade -1      (verify rollback works)
3. alembic upgrade head      (verify re-apply works)
```

---

## 9. Production Deployment Sequence

During a release that includes schema changes across multiple services:

```
1. Deploy Identity & Access Service      (migrates identity schema)
2. Wait for health check to pass
3. Deploy Core Domain Service            (migrates agents, skills, mobs, workspaces)
4. Wait for health check to pass
5. Deploy System Generator Service       (migrates generator schema)
6. Deploy Guardrail Service              (migrates guardrails schema)
7. Deploy Audit & Governance Service     (migrates governance schema)
```

Steps 5-7 can run in parallel since those schemas have no mutual dependencies.

ECS deployment uses rolling updates (blue/green), so the old application code continues running while migrations execute. This is why backward compatibility (Section 5.1) is non-negotiable.
