# Bedrock KB

## Concept

Bedrock Knowledge Base authoring is the dept-admin surface that turns a
`governance.department_knowledge_bases` row into a real, queryable retriever
backed by one of four AWS stores. It ships as part of the Tool Studio era
(Phase 3) and is wired end-to-end: create KB, attach S3 data source, kick
ingestion, poll job to `SUCCEEDED`.

The feature spans two distinct retrieval families that share a table but do
not share a code path:

1. **Bedrock Knowledge Bases** — S3 Vectors, OpenSearch Serverless, Aurora
   pgvector. A2TW calls `bedrock-agent.CreateKnowledgeBase`,
   `CreateDataSource`, `StartIngestionJob`, `GetIngestionJob`. Ingestion runs
   in Bedrock; we mirror progress into Postgres.
2. **Kendra** — register-only. The admin gives us an existing
   `kendra_index_id`; we `DescribeIndex` to validate it, then persist a row.
   A2TW never creates Kendra indexes (`kendra_service.py:7` calls out the
   $810+/mo floor) and never owns ingestion for them.

This is explicitly separate from the Expert Agent retrieval surface. Dept
admins here are building organizational knowledge bases scoped to their
department; Expert Agent is a different affordance with different tools.

## Data model

Migration `scripts/migrations/020_dept_admin_workstation.sql` backfills two
schemas (`knowledge.*` and `governance.department_knowledge_bases`) that were
latent in the init SQL but never migrated.

| Table | Purpose | Key columns |
|---|---|---|
| `governance.department_knowledge_bases` | Dept-scoped KB row the admin picks from the Dept workstation | `id`, `department`, `name`, `source_type`, `source_config` JSONB, `status` (`draft`/`published`/`archived`) |
| `knowledge.knowledge_bases` | Canonical KB record (owner, status, Bedrock IDs, vector-store type) | `id`, `owner_id`, `source_type`, `status`, `bedrock_kb_id`, `bedrock_kb_arn`, `embedding_model_arn`, `vector_store_type`, `vector_store_config` JSONB, `kendra_index_id`, `dept_kb_id` FK |
| `knowledge.kb_data_sources` | S3 data sources attached to a Bedrock KB | `id`, `kb_id` FK, `bedrock_data_source_id`, `s3_bucket`, `s3_prefix`, `inclusion_prefixes[]`, `exclusion_prefixes[]`, `chunking_config` JSONB |
| `knowledge.kb_bedrock_ingestion_jobs` | One row per sync attempt; polled by the UI | `id`, `kb_id`, `data_source_id`, `bedrock_ingestion_job_id`, `status` enum, `statistics` JSONB, `failure_reasons[]`, `started_by` |

Enums defined in the migration:

- `knowledge.kb_vector_store_type`:
  `s3_vectors | opensearch_serverless | aurora_pgvector | kendra` at
  `020_dept_admin_workstation.sql:131`.
- `knowledge.ingestion_job_status`:
  `starting | in_progress | complete | failed` at
  `020_dept_admin_workstation.sql:141`.

## Key files

- `services/core_domain/app/routers/kb_build.py` — dept-admin routes under
  `/api/v1/kb-build/*`. Registered in `services/core_domain/app/main.py:71`.
- `services/core_domain/app/services/kb_build_service.py` — Bedrock
  `bedrock-agent` wrapper: KB lifecycle, storage-config builder, ingestion
  polling.
- `services/core_domain/app/services/kendra_service.py` — register-only
  Kendra path.
- `packages/a2tw_common/a2tw_common/aws_arn_guard.py` — `validate_org_arn`
  confused-deputy guard, `sanitize_aws_error` for error text.
- `scripts/migrations/020_dept_admin_workstation.sql` — tables, enums, FKs,
  triggers.
- `frontend/packages/user-portal/src/features/dept/DeptWorkstationPage.tsx` —
  UI tabs (Bedrock KB builder, Kendra register).
- `frontend/packages/api-client/src/hooks/useDeptWorkstation.ts` — React
  Query hooks; ingestion job polling loop at line 108.
- `infra/cdk/config/services.ts:59` — ALB path pattern `/api/v1/kb-build*`
  → core-domain target group.

No shared Bedrock-KB client wrapper exists in
`packages/a2tw_common/a2tw_common/clients/aws/` today; the service constructs
`boto3.client("bedrock-agent", ...)` inline at `kb_build_service.py:75` and
`boto3.client("kendra", ...)` at `kendra_service.py:49`.

## API surface

All routes require dept-admin scope (`require_dept_admin`) and dept-ownership
verification (`assert_owner_dept_scope`) against the referenced
`dept_kb_id` / `kb_id`. Everything is mounted at the core-domain service and
prefixed with `/api/v1/kb-build`.

| Method | Path | Handler | Purpose |
|---|---|---|---|
| POST | `/bedrock/knowledge-bases` | `create_bedrock_kb` (`kb_build.py:100`) | Create a Bedrock KB against a vector store |
| POST | `/bedrock/knowledge-bases/{kb_id}/data-sources` | `add_kb_data_source` (`kb_build.py:129`) | Register an S3 data source |
| POST | `/bedrock/knowledge-bases/{kb_id}/data-sources/{ds_id}/ingest` | `start_ingestion` (`kb_build.py:157`) | Kick off a sync |
| GET | `/bedrock/ingestion-jobs/{job_id}` | `get_ingestion_job` (`kb_build.py:179`) | Poll Bedrock and refresh the row |
| POST | `/kendra/register` | `register_kendra_index` (`kb_build.py:206`) | Register an existing Kendra index as a dept retriever |

Every successful mutation writes an `AuditLogger` record (`kb.bedrock.create`,
`kb.data_source.create`, `kb.ingest.start`, `kb.kendra.register`).

## Request flow

Dept-admin creates a Bedrock KB and ingests an S3 corpus:

1. Admin opens **Dept → Workstation → Bedrock KB builder**
   (`DeptWorkstationPage.tsx:102`, `KbBuilder` tab).
2. They select an existing `governance.department_knowledge_bases` row via
   `DeptKbPicker`. The feature does **not** create that row — it's authored
   on the Dept Knowledge Bases page.
3. They pick a vector store (`s3_vectors` / `opensearch_serverless` /
   `aurora_pgvector`), fill in `role_arn`, `embedding_model_arn`, and the
   per-store `vector_store_config` (bucket ARN / collection ARN + index name
   / Aurora resource+secret+db+table).
4. Frontend `useCreateBedrockKb` (`useDeptWorkstation.ts:75`) POSTs to
   `/api/v1/kb-build/bedrock/knowledge-bases`. The router calls
   `_assert_dept_kb_scope` (`kb_build.py:69`) to verify the admin owns the
   target dept KB, then `KbBuildService.create_bedrock_kb`
   (`kb_build_service.py:178`).
5. `_build_storage_config` (`kb_build_service.py:87`) maps the requested
   vector store to Bedrock's `storageConfiguration` shape; every ARN passes
   through `validate_org_arn`.
6. Bedrock `CreateKnowledgeBase` is called under a deterministic idempotency
   token (`sha256(dept_kb_id:name)[:32]`, `kb_build_service.py:212`) so
   double-clicks collapse inside Bedrock's 8h dedup window.
7. On success, a row lands in `knowledge.knowledge_bases` with
   `status='indexing'`, `bedrock_kb_id`, `bedrock_kb_arn`, and the
   `dept_kb_id` FK linking governance → knowledge.
8. Admin adds an S3 data source. `add_s3_data_source`
   (`kb_build_service.py:278`) promotes a bare `s3_prefix` into Bedrock's
   `inclusionPrefixes` list and defaults chunking to 300-token fixed chunks
   with 20% overlap.
9. Admin clicks Ingest. `start_ingestion_job` (`kb_build_service.py:374`)
   enforces an in-flight cap (`INGESTION_INFLIGHT_LIMIT = 3`,
   `kb_build_service.py:44`) per KB, then calls
   `bedrock-agent.StartIngestionJob`.
10. UI polls `GET /bedrock/ingestion-jobs/{job_id}` every 3 seconds
    (`useDeptWorkstation.ts:108`). Polling stops once `status` is `complete`
    or `failed`. `refresh_ingestion_job` (`kb_build_service.py:448`) calls
    `GetIngestionJob`, maps Bedrock's `STARTING/IN_PROGRESS/COMPLETE/FAILED`
    into our enum via `_STATUS_MAP` (`kb_build_service.py:523`), persists
    statistics + failure reasons, and on `complete` flips the parent KB row
    to `status='ready'`, stamps `last_indexed_at = NOW()`.

## Extending this feature

**Add a new vector store option** (e.g. MongoDB Atlas, Neptune Analytics):

1. Extend the `knowledge.kb_vector_store_type` enum in a new migration
   (`ALTER TYPE ... ADD VALUE`, outside a transaction — see how the existing
   migration defers the `kendra` addition).
2. Add a constant in `kb_build_service.py` next to `VECTOR_STORE_S3` and
   include it in `_BEDROCK_KB_STORES` if it's a real Bedrock KB store.
3. Extend `_build_storage_config` with a new branch mirroring Bedrock's
   required shape for that store type. Validate every ARN with
   `validate_org_arn`.
4. Extend the `BedrockKbCreateBody.vector_store_type` docstring and add the
   value to the workstation form's store picker in
   `DeptWorkstationPage.tsx`.

**Add a new data-source binding type** (e.g. Confluence, web crawler):

1. Extend the `knowledge.kb_data_source_type` enum
   (`020_dept_admin_workstation.sql:137`).
2. Add a sibling to `add_s3_data_source` on `KbBuildService` that builds the
   appropriate `dataSourceConfiguration` block (Bedrock's CONFLUENCE / WEB /
   SALESFORCE / SHAREPOINT variants).
3. Broaden `KbDataSourceCreateBody` or add a second request body; route
   through a new POST under `/bedrock/knowledge-bases/{kb_id}/data-sources`.
4. The ingestion flow is store-agnostic on Bedrock's side — no changes
   needed to `start_ingestion_job` / `refresh_ingestion_job`.

## Gotchas

- **Kendra is register-only, not ingestion.** `register_existing_index`
  (`kendra_service.py:57`) calls `DescribeIndex` and persists a
  `knowledge_bases` row — we never create the index, never manage its data
  sources, never poll ingestion. The cost floor ($810+/mo/index) is why.
  Don't surface Kendra in the Bedrock `vector_store_type` picker;
  `create_bedrock_kb` explicitly rejects it at `kb_build_service.py:194`.
- **Confused-deputy guard runs at the API layer, not via IAM.** The dept
  admin supplies arbitrary `role_arn`, `bucket_arn`, `collection_arn`,
  `resource_arn`, `credentials_secret_arn`, `kendra_index_id`. IAM scoping
  is too loose — the core-domain task role can legitimately talk to any
  account it trusts. Instead every ARN passes through `validate_org_arn`
  (`aws_arn_guard.py`) which rejects anything whose account ID is not in
  `A2TW_ORG_AWS_ACCOUNT_IDS`. For Kendra we don't even trust the provided
  `kendra_index_id` — we call `DescribeIndex`, pull the `IndexArn` off the
  response, and validate **that** (`kendra_service.py:83`).
- **S3 prefix CHECK constraint is defense-in-depth, tool-coder only.** The
  migration's `chk_tcs_prefix_matches_id` constraint
  (`020_dept_admin_workstation.sql:369`) pins
  `tools.tool_coding_sessions.workspace_s3_prefix = 'tool-coder/' || id`
  so no DB row can reference another session's prefix even if API scope
  checks are bypassed. `knowledge.kb_data_sources.s3_prefix` is **not**
  pinned this way — it accepts any caller-supplied prefix, validated only
  at the API layer. If you add cross-dept sharing, revisit this.
- **Ingestion polling latency, not real-time.** The UI polls every 3s
  (`useDeptWorkstation.ts:111`); Bedrock's own status updates lag actual
  work by tens of seconds on large corpora. Polling stops once the job is
  terminal — if you change the status enum, update `refresh_ingestion_job`'s
  terminal check (`kb_build_service.py:484`) too, or the UI will spin
  forever.
- **In-flight ingestion cap is three per KB.** Exceeding it returns a 400
  from `start_ingestion_job` (`kb_build_service.py:404`). This protects
  against a malicious admin flooding Bedrock (per-GB billing); raise it
  only if you also add budget-alarm plumbing.
- **Bedrock API idempotency window is 8 hours.** The deterministic
  `sha256(dept_kb_id:name)` token means a second `create_bedrock_kb` with
  the same name inside 8h returns the original KB, not an error. If the
  admin deletes the KB outside A2TW and retries within 8h, Bedrock will
  fail the retry — tell them to rename.
