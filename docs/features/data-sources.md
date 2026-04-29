# Data sources

## Concept

A data source is a reusable, named binding to a **specific leaf resource**
inside a piece of discovered AWS infrastructure. Resource discovery produces
coarse objects — a whole S3 bucket, a DynamoDB table, a Bedrock KB. A data
source narrows that down to the exact slice an AI system needs (an S3 prefix
under a bucket, a particular index inside an OpenSearch domain) and attaches
human-authored `instructions` that describe how the AI should use it. Data
sources are owned by a user, stored in the `data_sources` Postgres schema
under the `core-domain` service, and are bound into MOBs and workspaces via
junction tables. The Expert Agent reads them when it generates proposals, and
their `instructions` become part of the design context it reasons over.

## Data model

Three tables, all in schema `data_sources` (see
`scripts/migrations/008_data_sources.sql`):

| Table | Purpose | Key columns |
| --- | --- | --- |
| `data_sources.data_sources` | One row per source | `id`, `user_id`, `name`, `source_type`, `source_config` (JSONB), `discovered_resource_arn`, `region`, `status`, `instructions` |
| `data_sources.mob_data_sources` | MOB junction | PK (`mob_id`, `data_source_id`), FK cascade on delete |
| `data_sources.workspace_data_sources` | Workspace junction | PK (`workspace_id`, `data_source_id`), FK cascade on delete |

`source_type` is constrained to one of five values by a CHECK constraint
(`scripts/migrations/008_data_sources.sql:29-31`). `status` is constrained to
`active | archived | error`. A GIN index on `source_config` supports JSON
filter queries.

`instructions` was added post-launch by migration 010
(`scripts/migrations/010_instructions.sql:6`) as `TEXT NOT NULL DEFAULT ''`,
so older rows are present but empty.

The JSONB shape inside `source_config` per type (enforced only by the
frontend builder and service layer, not the DB):

| `source_type` | `source_config` keys | Example |
| --- | --- | --- |
| `s3_prefix` | `bucket`, `prefix` | `{"bucket": "sales-data", "prefix": "reports/2026/"}` |
| `dynamodb_table` | `table_name` | `{"table_name": "customer_profiles"}` |
| `bedrock_kb` | `kb_id` | `{"kb_id": "ABC123DEF"}` |
| `rds_database` | `instance_id`, `database_name` | `{"instance_id": "prod-pg", "database_name": "orders"}` |
| `opensearch_index` | `domain_name`, `index_name` | `{"domain_name": "logs", "index_name": "access-2026"}` |

The frontend `formatConfig` helper in
`frontend/packages/user-portal/src/features/data-sources/DataSourcesPage.tsx:29`
is the canonical reference for what each shape renders as.

## Key files

- Router: `services/core_domain/app/routers/data_sources.py`
- Service (raw SQL): `services/core_domain/app/services/data_source_service.py`
- Pydantic schemas: `services/core_domain/app/schemas/data_sources.py`
- Migrations: `scripts/migrations/008_data_sources.sql`,
  `scripts/migrations/010_instructions.sql`
- Router registration: `services/core_domain/app/main.py:58,68`
- Frontend page: `frontend/packages/user-portal/src/features/data-sources/DataSourcesPage.tsx`
- Expert Agent consumer tool: `list_workspace_data_sources` in
  `services/system_generator/app/services/agent_tools.py`
- Expert Agent prompt guidance:
  `services/system_generator/app/services/prompt_assembler.py:37,51`

## API surface

All routes are mounted at `/api/v1/data-sources` and require the
`workspaces:create` or `workspaces:update` permission for mutations. Reads
are role-scoped: role level > 1 only sees their own rows
(`data_source_service.py:65-67`).

CRUD:

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/data-sources` | Create — body is `DataSourceCreate` (`schemas/data_sources.py:12`) |
| `GET` | `/data-sources?source_type=&offset=&limit=` | List with optional `source_type` filter |
| `GET` | `/data-sources/{ds_id}` | Fetch one |
| `PATCH` | `/data-sources/{ds_id}` | Partial update of `name`, `description`, `source_config`, `status`, `instructions` |
| `DELETE` | `/data-sources/{ds_id}` | Delete |

Bindings:

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/data-sources/{ds_id}/mobs` | Body `{"mob_id": "..."}` — bind to a MOB |
| `DELETE` | `/data-sources/{ds_id}/mobs/{mob_id}` | Unbind from a MOB |
| `POST` | `/data-sources/{ds_id}/workspaces` | Body `{"workspace_id": "..."}` — bind to a workspace |
| `DELETE` | `/data-sources/{ds_id}/workspaces/{ws_id}` | Unbind from a workspace |

Binding uses `ON CONFLICT DO NOTHING` (idempotent;
`data_source_service.py:182-187`). Every mutation writes an `AuditLogger`
event keyed to `data_source` (`routers/data_sources.py:27,71,85,105,140`).

## Request flow

1. **Create** — user opens the data sources page, clicks Create, picks a
   source type, picks a discovered resource from the filtered list (filtering
   by `typeMap` in `DataSourcesPage.tsx:67`), then fills in the leaf details
   (e.g. the prefix path for S3). They add free-form `instructions` describing
   how the AI should treat this data (constraints, PII rules, access
   patterns). `POST /data-sources` persists the row; `source_config` is
   serialised via `json.dumps` and cast to JSONB
   (`data_source_service.py:29-38`).
2. **Bind to MOB** — user binds the source to a MOB so the agents that
   compose that MOB can see it. `POST /data-sources/{id}/mobs` writes a
   junction row.
3. **Expert Agent reads** — when the user starts a system-generation session
   in the workspace, the Expert Agent must call `list_workspace_data_sources`
   (listed as a mandatory inspection step at
   `prompt_assembler.py:37`). The returned records, including `instructions`,
   are folded into proposal reasoning. The assembler prompt explicitly tells
   the agent to "incorporate them into your system design"
   (`prompt_assembler.py:51`). Proposals then reference the source by UUID in
   each agent's `data_sources` array (`prompt_assembler.py:91`).

## Extending this feature

To add a sixth source type (worked example: `kendra_index`):

1. **Migration.** The `source_type` column is a `VARCHAR(30)` gated by a
   CHECK constraint, not a Postgres enum
   (`008_data_sources.sql:29-31`). Write a new migration that drops and
   recreates the constraint with the new value included. No table rewrite
   needed.
2. **Pydantic.** Add the literal to `SourceType` in
   `services/core_domain/app/schemas/data_sources.py:9`. This is the only
   place API-level validation happens for the type string.
3. **Service validation (optional but recommended).** The service layer
   stores `source_config` blindly as JSONB. If the new type has required
   keys, add a validator in `DataSourceService.create_data_source`
   (`data_source_service.py:23`) that raises on missing keys.
4. **Frontend builder.** Extend `SOURCE_TYPE_META` and `formatConfig` in
   `DataSourcesPage.tsx:20,29`, add the new `resource_type` to the `typeMap`
   at line 67, and add a switch arm in `handleCreate` (around line 91) to
   build the `source_config` object from form fields.
5. **Expert Agent wiring.** `list_workspace_data_sources` already returns
   whatever is in the DB, so no backend change is required there, but update
   `prompt_assembler.py:37-38` so the agent knows the new type exists.

## Gotchas

- **`source_config` is loose JSONB.** There is no DB-level schema for the
  object; the CHECK constraint only enforces the outer `source_type`
  string. A malformed `s3_prefix` row with no `bucket` key will insert
  successfully and break downstream consumers. Validate at the service
  layer if it matters.
- **`instructions` may be empty on legacy rows.** Migration 010 shipped after
  the feature had users, so any data source created before 010 has
  `instructions = ''`. The service normalises `NULL` to `''` in
  `_row_to_dict` (`data_source_service.py:258`), so callers always see a
  string, but an empty string still means "no guidance" — don't treat it as
  "must follow these rules".
- **No cross-user deduplication.** Two different users pointing at the same
  `s3://bucket/prefix/` create two independent rows with two different UUIDs.
  Proposals and MOB bindings refer to these by UUID, so the "same" data
  source referenced by different users is not the same row.
- **Role-scoped reads.** Role level 1 (admin) sees everyone's data sources;
  higher role levels see only their own (`data_source_service.py:65-67,89-91`).
  Lists with `source_type` filter combine with the user scope — don't assume
  a global view.
- **Binding endpoints do not validate the target.** `bind_to_mob` /
  `bind_to_workspace` do not check that the MOB or workspace actually
  exists; they just insert junction rows. A dangling binding is possible if
  the target is deleted outside the cascade path (cascade is defined only
  on the `data_source_id` FK, not on `mob_id` / `workspace_id`;
  `008_data_sources.sql:46-49,58-61`).
