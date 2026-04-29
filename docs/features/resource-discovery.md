# Resource discovery

## Concept

Resource discovery lets a user point A2TW at their own AWS account and get a
catalog of the resources that can be bound into an agent system — foundation
models, knowledge bases, Bedrock Agents, Guardrails, S3 buckets, DynamoDB
tables, Lambdas, SQS queues, EC2, ECS clusters + services, RDS (instances and
Aurora clusters), OpenSearch domains. The user uploads AWS access keys once
via `POST /credentials`; every scan thereafter assumes those keys through
boto3, merges 13 parallel scanners into a single flat list of discovered
resources, and caches the result in Redis for 5 minutes. Resource-plane UIs
(proposal binding, deployment package resource selection, the Dept admin
Bedrock KB picker) all read the same cache. Separately, a catalog of
**third-party** building blocks — 320 MCP servers across 7 registries and
374 agent skills across 4 source groups — is maintained as a two-tier
Redis cache with live SSE live-search when the hot tier is thin. The
credential service owns both surfaces (port 8002, schema `credentials`).

## Data model

Two Postgres tables in the `credentials` schema, plus two governance tables
that the resource plane reads/writes downstream. Catalog state (MCP + skills)
lives in Redis only — no Postgres row.

| Table | Purpose |
|-------|---------|
| `credentials.credential_profiles` | AWS access key / secret pairs per user. `encrypted_payload` is base64(JSON) today; KMS envelope planned. One row per `(user_id, name)`. See `scripts/migrations/add_credential_profiles_table.sql`. |
| `credentials.runtime_roles` | IAM role ARNs the deployed agent assumes at **runtime** (distinct from the control-plane keys above). `source` is `byo`, `scoped_template`, or `default`. One row per `(workspace_id, arn)`. See `scripts/migrations/021_runtime_roles.sql`. |
| `governance.authorized_resources` | Global catalog written when an admin authorizes a discovered resource for platform-wide use. `resource_type` ∈ `skill`, `mcp_server`, `tool`, `model`, `knowledge_base`. See `scripts/init-schemas.sql:1831`. |
| `governance.department_resource_selections` | Per-department pick-list drawn from the global catalog. See `scripts/init-schemas.sql:1856`. |

Each discovered AWS resource is a flat dict, never persisted — it only lives
in the 5-min Redis blob and in API responses:

```
{
  "resource_type": "bedrock_model" | "s3_bucket" | "dynamodb_table" | ...
  "category":      "LLM" | "Storage" | "Database" | "Compute"
                 | "Security" | "Messaging" | "Knowledge" | "AI Agent",
  "subcategory":   <provider for LLMs, service family for compute>,
  "name":          <display name, falls back to id>,
  "arn":           <full ARN>,
  "region":        <region or "global">,
  "summary":       <one-line human string>,
  "details":       { ...scanner-specific... }
}
```

## Key files

Everything is under `services/credential/app/`.

- `main.py:52` — `create_app()`, router registration order. `runtime_roles`
  is registered before `credentials` on purpose: its prefix `/credentials/roles`
  would otherwise be shadowed by `/credentials/{credential_id}`.
- `dependencies.py:8` — `get_session` sets `search_path` to
  `credentials, identity, public`. `get_current_user` reads dev-auth headers
  with a query-param fallback (see gotchas).
- `routers/credentials.py` — AWS-key CRUD (`POST/GET/DELETE /api/v1/credentials`).
- `routers/resources.py` — `POST /scan`, `GET /resources`, `GET /resources/detail`.
- `routers/bedrock.py` — Bedrock foundation-model catalog (live API or static).
- `routers/mcp_servers.py` — MCP server catalog, SSE live-search, selection-record.
- `routers/skill_catalog.py` — skill catalog, SSE live-search, selection-record.
- `routers/runtime_roles.py` — runtime IAM role registration / scoped-template create.
- `services/credential_service.py` — base64 encode/decode, `get_decrypted_credentials`
  (internal; never exposed).
- `services/resource_discovery.py` — all 13 scanners in one file, dispatched by
  `_discover_all` (line 94). Each `_scan_*` method is a pure boto3 wrapper that
  emits the resource dict shape above. `_get_detail` (line 656) handles rich
  detail for `knowledge_base` and `bedrock_agent`.
- `services/bedrock_catalog.py` — live + static Bedrock foundation-model lookup.
- `services/mcp_catalog.py` — two-tier Redis cache, sync diffing, SSE stream,
  promotion ZSET. `PROMOTION_THRESHOLD = 3`, `SSE_MAX_SECONDS = 45` (under ALB
  60s idle), `SSE_HEARTBEAT_SECONDS = 15`.
- `services/skill_catalog.py` — mirrors `mcp_catalog.py` for agent skills
  (Anthropic, community repos, `everything-claude-code`, GitHub search).
- `services/catalog_pins.py` + `catalog_pins.yaml` — YAML-driven pin/exclusion
  list loaded on every sync.
- `services/runtime_role_service.py` — IAM role register + scoped-template
  create, trust-policy validation against `bedrock-agentcore.amazonaws.com`.

All 13 AWS scanners live in the single `resource_discovery.py` file rather
than one-file-per-scanner; `_discover_all` fans them out through
`loop.run_in_executor` since boto3 is synchronous.

## API surface

All paths under `/api/v1`.

**Credential CRUD** (`routers/credentials.py`):

| Method + path | Purpose |
|---------------|---------|
| `POST /credentials` | Store a new AWS credential profile. Body: `{name, provider, access_key_id, secret_access_key, region}`. Upserts on `(user_id, name)`. |
| `GET /credentials` | List current user's credential profiles (masked). |
| `GET /credentials/{id}` | Get one (masked). |
| `DELETE /credentials/{id}` | Delete one. |
| `POST /credentials/{id}/validate` | Currently a mock stub. |

**AWS resource scan** (`routers/resources.py`):

| Method + path | Purpose |
|---------------|---------|
| `POST /resources/scan` | Trigger a full scan, return `{scan_id, status, resource_count}`. 202. |
| `GET /resources?category=<cat>` | Return cached (or freshly-scanned) resource list, optionally filtered by `category`. |
| `GET /resources/detail?resource_type=&resource_id=` | Rich detail; only implemented for `knowledge_base` + `bedrock_agent`. |

**Bedrock model catalog** (`routers/bedrock.py`):

| Method + path | Purpose |
|---------------|---------|
| `GET /resources/bedrock-models?provider=&live=` | Live `list_foundation_models` by default; `live=false` uses static fallback. |
| `GET /resources/bedrock-models/{model_id}` | Per-model detail. |
| `GET /resources/bedrock-models/{model_id}/capabilities` | Static capability matrix. |

**MCP catalog** (`routers/mcp_servers.py`):

| Method + path | Purpose |
|---------------|---------|
| `POST /resources/mcp-servers/sync` | Admin-only. Incremental sync across 7 registries, diffs by id, returns `{added, updated, removed, promoted_this_sync, ...}`. |
| `GET /resources/mcp-servers/sync-status` | Per-source `last_synced_at` + counts. |
| `GET /resources/mcp-servers?q=&category=&source=&limit=` | Browse Tier 1; falls through to Tier 2 when `len(results) < 5` and `q` is set. |
| `GET /resources/mcp-servers/detail?id=` | Full detail with tool schemas. |
| `GET /resources/mcp-servers/search-stream?q=` | **SSE**. Emits `cached` (immediate Tier 1 hits), then one `source` event per registry, `heartbeat` every 15s, `done` at end. Hard cap 45s. |
| `POST /resources/mcp-servers/selections` | Record a user pick → ZINCRBY the promotion counter (capped at 2×). |

**Skill catalog** (`routers/skill_catalog.py`) — same shape as MCP, prefix
`/resources/skills`. Slash-bearing IDs (`community:wondelai/skills/design-sprint`)
round-trip because the detail route uses `{skill_id:path}`.

**Runtime roles** (`routers/runtime_roles.py`, prefix `/credentials/roles`):

| Method + path | Purpose |
|---------------|---------|
| `GET /credentials/roles?workspace_id=` | List. Admins (`role_level <= 1`) see all; others see their own registrations. |
| `POST /credentials/roles` | Register a BYO role. Validates trust policy via `GetRole` before persisting. |
| `POST /credentials/roles/scoped-template` | Platform creates an `a2tw-<env>-ws-<short>-<name>` role with workspace-scoped inline policy. |
| `DELETE /credentials/roles/{role_id}` | Delete (best-effort IAM cleanup for `scoped_template`). |

## Request flow

### 1. Full AWS resource scan

```
User  →  POST /api/v1/credentials (once)
         └─ CredentialService.store_credential
              └─ base64(json) → credentials.credential_profiles.encrypted_payload
                 UPSERT ON CONFLICT (user_id, name)

User  →  POST /api/v1/resources/scan
         routers/resources.py:_get_discovery_svc
           └─ CredentialService.get_decrypted_credentials(user_id)
                SELECT ... WHERE user_id = :uid AND status = 'valid'
                for each row: base64.b64decode(encrypted_payload) → dict
           └─ ResourceDiscoveryService(redis, user_credentials=[...])

         ResourceDiscoveryService.trigger_scan
           └─ _discover_all(user_id)
                asyncio.get_running_loop().run_in_executor(None, scanner)
                for scanner in [ _scan_s3, _scan_bedrock_models,
                                 _scan_bedrock_knowledge_bases,
                                 _scan_bedrock_agents, _scan_bedrock_guardrails,
                                 _scan_dynamodb, _scan_lambda,
                                 _scan_secrets_manager, _scan_sqs,
                                 _scan_ec2, _scan_ecs, _scan_rds,
                                 _scan_opensearch ]
                  each scanner: self._client(service) → boto3 client
                                (uses self._user_creds[0] access keys)
                                list_* / describe_* call with RETRY_CONFIG
                                  (2 attempts adaptive, 5s connect, 15s read)
                                emit dict[resource_type, category, ...]
           └─ redis.setex("a2tw:resources:<uid>", CACHE_TTL=300, json)
           └─ return {scan_id, status, resource_count, scanned_at}

User  →  GET /api/v1/resources
         └─ redis.get("a2tw:resources:<uid>") → hit (within 5min) → return
            miss → run _discover_all again, cache, return
         └─ optional ?category= filter applied in-router
```

### 2. SSE live-search on the MCP catalog

```
Browser  →  EventSource("/api/v1/resources/mcp-servers/search-stream
                         ?q=redshift&x_dev_user_id=<uuid>&x_dev_user_email=<e>")
            (query-param auth because EventSource cannot set headers)

routers/mcp_servers.py:search_stream
  └─ MCPCatalogService.stream_search(q)
       deadline = now + 45s
       yield {event:"cached", data:{count, items:cached[:25]}}  # from Tier 1
       tasks = [fetch(source) for source in ALL_SOURCES]
       loop until deadline or all tasks done:
           asyncio.wait(tasks, timeout=min(remaining, 15s),
                        return_when=FIRST_COMPLETED)
           if nothing done this interval and 15s since last beat:
               yield {event:"heartbeat"}                  # ": heartbeat\n\n"
           for each completed task:
               items = await task; stamp tier=2, pinned=false
               yield {event:"source", data:{source, count, items:fresh}}
       await self._write_on_demand(new_items)             # Tier 2 HSET
           pipe.hset(ON_DEMAND_KEY, iid, json)
           pipe.setex(ON_DEMAND_TTL_KEY_PREFIX + iid, 86400, "1")
       yield {event:"done", data:{total_new}}

Browser clicks pick  →  POST /resources/mcp-servers/selections
                        └─ redis.zincrby(PROMOTION_ZSET, 1, item_id)
                           if score > 2×threshold: zadd XX cap to 6

Next admin sync (POST /mcp-servers/sync):
  └─ _consume_promotions: ZRANGEBYSCORE ≥3, ZREM
  └─ any item id in that set → item["promotion_force_tier1"] = True
  └─ split_by_tier(...) honours the flag, item joins Tier 1 on write
```

## Extending this feature

- **Add a new AWS scanner.** Add `_scan_<thing>` to
  `services/resource_discovery.py` returning a list of resource dicts with the
  shape in the data-model section. Append it to the `scanners` list in
  `_discover_all` (line 100). Pick a `category` from the existing 8 — if you
  need a new one, also update downstream filter dropdowns in the frontend.
- **Add a new resource category.** Just emit it from a scanner — the field is
  a free-form string. If the UI filters by it, add the label there and to any
  governance dropdowns. No schema change.
- **Add a new MCP registry source.** Add a fetcher to
  `a2tw_common.clients.mcp_registry` and append the source name to
  `ALL_SOURCES`. `_sync_unlocked` will automatically include it next run; per-
  source caps come from `a2tw_common.clients.catalog_tiers.DEFAULT_MCP_CAPS`
  (override via `A2TW_MCP_CAPS_*` env).
- **Add a new pin.** Edit `services/catalog_pins.yaml`:

  ```yaml
  mcp:
    pins:
      - { source: awslabs_mcp, name: new-server-name }
  ```

  The name must match the upstream directory name exactly (see R-027). No
  restart needed — `load_pins` is called on every sync.
- **Add a skill source.** Mirror the MCP pattern in `services/skill_catalog.py`
  and append to `ALL_SKILL_SOURCES`. `everything_claude_code` is already
  separated out so it can use its own larger cap (`MAX_SKILL_DIRS_ECC = 200`).

## Gotchas

- **R-011: task-role fallback leaks cross-project resources.**
  `ResourceDiscoveryService._client` (line 125) currently falls back to the
  ECS task role when `self._user_creds == []`. In the shared Isengard account
  that exposes every sibling project's resources (gaming-ops-demo, homecrab,
  etc.) to any A2TW user who hasn't uploaded their own keys. The fix is a
  10-line change: return an empty list when there are no stored credentials,
  no fallback. Tracked in `dev_journal/risk-backlog.md`.
- **Query-param SSE auth is by design.** Browser `EventSource` cannot set
  custom headers, so `resolve_user_from_headers`
  (`packages/a2tw_common/a2tw_common/auth.py:40`) accepts `?x_dev_user_id=` +
  `?x_dev_user_email=` as a fallback. Any frontend consuming SSE
  (`useDeploymentEvents`, the search-stream hook) must append those query
  params or the stream will 401. This is dev-auth only; the production auth
  path is headers-only.
- **R-027: pin YAML is hand-maintained.** The first Phase 4 deploy had 9 of 10
  pins silently unresolved because scenario-level names (`athena-mcp-server`,
  `kendra-mcp-server`) didn't match upstream `awslabs/mcp` directory names
  (`dynamodb-mcp-server`, `amazon-kendra-index-mcp-server`). Nothing alerts on
  drift today; plan is a `GET /resources/mcp-servers/pins/report` admin
  endpoint listing pins that failed to resolve on the last sync. When editing
  `catalog_pins.yaml`, verify the `name` against the upstream directory.
- **R-030: promotion counter is global, not per-user.** `ZINCRBY
  a2tw:mcp:promotion_counts item_id 1` does not key on user, so any
  authenticated user can force-promote a Tier 2 item into Tier 1 with 3 POSTs
  to `/selections`. The 2×threshold cap (`PROMOTION_THRESHOLD * 2 = 6`) only
  stops runaway score growth, not single-user gaming. Fix is hash-per-user
  (`HINCRBY item:user 1`) and count unique users over threshold.
- **5-min Redis TTL.** `CACHE_TTL = 300` in `resource_discovery.py:16`. Any UI
  reading discovered resources sees state up to 5 min stale. The
  `POST /scan` endpoint bypasses the cache for the next read but the cache key
  is `a2tw:resources:<user_id>` — scans by one user do not refresh another
  user's cache even on the same AWS account. There is no explicit
  invalidation on `POST /credentials` either, so after adding a new key the
  user may need to wait out the TTL or re-trigger `POST /scan`.
- **`POST /credentials` encryption is base64, not KMS.** The `encrypted_payload`
  column (`credential_service.py:17`) stores base64(JSON) today. Anyone with
  database read access can recover the raw AWS secret. KMS envelope encryption
  is planned but not shipped; do not treat this column as confidential at rest.
- **`_scan_ec2` loses the AZ-to-region mapping** for AZ names that don't end
  in a single letter (`us-east-1a` → `us-east-1` works; `us-gov-east-1a`
  doesn't). Line 488: `inst.get("Placement", {}).get("AvailabilityZone",
  "us-east-1")[:-1]`. Low-impact today because scans run against commercial
  regions only.
