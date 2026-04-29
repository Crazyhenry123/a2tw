# Dept MCP gateway

## Concept

Every department in A2TW gets **exactly one shared AgentCore MCP gateway**.
Dept admins curate the tool surface on it: which globally-approved MCP servers
to enable, which skills, and which Lambda-backed department-authored tools.
Every deployed agent owned by a user in that department attaches to the same
gateway at `configure_gateway` time and calls tools through it with
per-invocation user identity. Phase 3 (session 012) flipped the topology
from one gateway per deployment to one per department — the per-deployment
design proliferated gateways, couldn't share OAuth sessions across agents,
and forced re-provisioning on every redeploy. The per-dept model makes the
gateway a long-lived, dept-admin-owned asset; a deploy either finds the
dept's gateway or fails closed telling the user to ask their dept admin to
add a resource.

The primary owner is `services/core_domain/app/services/dept_gateway_manager.py`.
It exposes three concerns: **ensure** (create the AgentCore gateway on first
MCP/skill/tool add for the dept, idempotent), **sync** (reconcile the set of
gateway targets against the current selections + live dept tools), and
**remove** (take an MCP/skill/tool off the gateway with one of four mitigation
modes). The deployment pipeline is a pure consumer — it never writes to this
system; it only looks up the existing gateway id and attaches.

## Data model

Migration `scripts/migrations/022_department_gateway_and_tools.sql` introduced
six tables (all in schema `governance`) plus a `department` column on
`workspaces.workspaces`.

### `governance.department_gateways` — one row per department

| Column | Type | Purpose |
| --- | --- | --- |
| `id` | UUID | PK |
| `department` | VARCHAR(200) | **UNIQUE** — one gateway per dept |
| `agentcore_gateway_id` | VARCHAR(256) | The AgentCore-assigned gateway id returned by `CreateGateway` |
| `gateway_arn` | TEXT | Full ARN when available |
| `role_arn` | TEXT NOT NULL | Role AgentCore assumes when invoking Lambda targets; sourced from env `agentcore_gateway_role_arn` |
| `status` | `active \| decommissioned` | Soft-delete via decommissioned |
| `last_synced_at` | TIMESTAMPTZ | Stamped by `sync_targets` |
| `created_by` / `created_at` / `updated_at` | — | Audit |

Constraints: `UNIQUE (department)` plus a covering index
`idx_dept_gateway_dept_status (department, status)`
(`022_department_gateway_and_tools.sql:259-260`).

### `governance.department_mcp_selections` — dept's enabled MCP servers

FK → `governance.authorized_resources(id)` (resource_type must be
`mcp_server`). Columns of note: `credential_mode` in
(`shared_service`, `per_user_oauth`, `per_user_secret`), `credential_config`
JSONB, `status` in (`live`, `deprecating`), `deprecate_until`. Unique on
`(department, authorized_resource_id)`. The paired-constraint
`chk_dept_mcp_deprecate_pair` forces `deprecate_until IS NOT NULL` whenever
status is `deprecating` (`022_department_gateway_and_tools.sql:343-349`).

### `governance.department_skill_selections` — dept's enabled skills

FK → `skills.skills(id)`. Same `live`/`deprecating` lifecycle + paired
constraint. Removal = `DELETE` (the catalog row is the canonical record;
the selection is a pointer).

### `governance.department_tools` — dept-authored Lambda-backed tools

Full state machine. Columns:

| Column | Type | Purpose |
| --- | --- | --- |
| `tool_name` | VARCHAR(200) | URL-safe slug, unique per dept |
| `display_name` | VARCHAR(256) | UI label |
| `implementation_type` | `lambda_upload \| lambda_arn` | Upload vs point-at-existing |
| `lambda_arn` | TEXT | Populated for both types once built |
| `lambda_source_s3_key` | VARCHAR(512) | Only for `lambda_upload` |
| `runtime_config` | JSONB (<32 KiB) | Timeout, memory, env overrides |
| `input_schema` / `output_schema` | JSONB | MCP `inlinePayload` schemas |
| `status` | enum | `draft → pending_approval → approved → live → deprecating → removed`, plus `rejected` from submit |
| `deprecate_until` | TIMESTAMPTZ | Required when status=`deprecating` |

A trigger `trg_dept_tools_transition` enforces the allowed state edges so
direct UPDATEs can't jump tools out of the approval workflow
(`022_department_gateway_and_tools.sql:377-413`).

### `governance.dept_tool_approval_requests` — global admin review queue

`status` in (`pending`, `approved`, `rejected`, `withdrawn`). A unique
partial index `uq_dept_tool_approval_pending_one` enforces "at most one
pending request per tool" at the DB level
(`022_department_gateway_and_tools.sql:241-243`). `scan_result` JSONB holds
the output of `dept_tool_scanner.scan_dept_tool()`; the approve endpoint
refuses to act unless `scan_result.overall` is in `('pass', 'warn')`
(`admin_approvals.py:95-107`).

### `governance.dept_tool_removal_audit` — append-only audit

Written by `remove_resource` and by two `AFTER DELETE` triggers on the
selection tables (`022_department_gateway_and_tools.sql:422-464`) so a
cascade-driven disappearance still leaves a trail for dept admins.
`impact_snapshot` JSONB captures the binding graph at removal time.

### `workspaces.workspaces.department`

Added by migration 022 so a workspace remembers the dept it was built
against — user transfers between departments can't silently redirect a
deployed agent to a different gateway
(`022_department_gateway_and_tools.sql:266-278`).

## Key files

- `services/core_domain/app/services/dept_gateway_manager.py` — primary owner.
  `ensure_gateway` (`:59-159`), `sync_targets` (`:175-269`),
  `_collect_desired_targets` (`:271-372`), `tool_impact_report` (`:376-548`),
  `remove_resource` (`:593-693`).
- `services/core_domain/app/routers/dept_tools.py` — dept-admin HTTP surface.
- `services/core_domain/app/routers/admin_approvals.py` — global-admin approve/reject.
- `services/core_domain/app/services/dept_tool_scanner.py` — pre-approval
  static scan, called from `dept_tools.submit_dept_tool_for_approval`
  (`dept_tools.py:808-820`).
- `services/deployment/app/services/build_orchestrator.py` — step 3
  `configure_gateway`; pure reader, fails closed when the dept has no
  gateway (`:454-500`).
- `packages/a2tw_common/a2tw_common/clients/aws/agentcore_gateway.py` —
  boto3 wrapper (`create_gateway`, `list_targets`, `create_target`,
  `update_target`, `delete_target`).
- `packages/a2tw_runtime/a2tw_runtime/gateway/tools.py` — runtime-side
  wrapper. `load_gateway_tools()` reads `AGENTCORE_GATEWAY_URL` and wraps
  each allowlisted target as a Strands `@tool` (`:48-116`).
- `packages/a2tw_runtime/a2tw_runtime/gateway/identity.py` —
  `get_user_access_token()` pulls the workload access token for the
  current invocation from AgentCore context.
- `scripts/migrations/022_department_gateway_and_tools.sql` — schema.

## API surface

Everything dept-facing is prefixed `/dept` and requires
`require_dept_admin` (`a2tw_common.dependencies`). Global-admin routes are
under `/admin/dept-tool-approvals`.

### Gateway lifecycle

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/dept/gateway/ensure` | Create the gateway on AgentCore if missing; return the row |
| `POST` | `/dept/gateway/sync` | Re-reconcile gateway targets against current selections/tools |
| `GET` | `/dept/gateway` | Fetch the dept gateway row (may be `null`) |

### MCP selections

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/dept/mcp-selections` | List dept's enabled MCPs |
| `POST` | `/dept/mcp-selections` | Enable a globally-authorized MCP for this dept (auto-ensures gateway, auto-syncs) |
| `GET` | `/dept/mcp-selections/{id}/impact` | Removal-impact preview |
| `DELETE` | `/dept/mcp-selections/{id}` | Remove with `{mitigation_mode, deprecate_window_days}` body |

### Skill selections

Mirror of MCP selections at `/dept/skill-selections` (same impact / delete
shape). FK is to `skills.skills` and skill must be globally `approved`
(`dept_tools.py:530-534`).

### Department tools (Lambda-backed)

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/dept/tools?status=` | List dept tools; optional status filter |
| `POST` | `/dept/tools` | Create in `draft`. Validates lambda ARN shape, allowed-accounts list, s3 bucket prefix allowlist (`dept_tools.py:46-166`) |
| `PATCH` | `/dept/tools/{id}` | Edit while in `draft` or `rejected` only |
| `POST` | `/dept/tools/{id}/submit` | Run `scan_dept_tool`, attach `scan_result`, flip to `pending_approval`. 400s if scan `overall=fail` |
| `POST` | `/dept/tools/{id}/publish` | `approved → live` and push as gateway target |
| `GET` | `/dept/tools/{id}/impact` / `DELETE /dept/tools/{id}` | Impact + removal |

### Global-admin approvals (`admin_approvals.py`)

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/admin/dept-tool-approvals?status=` | Queue (default `pending`) |
| `POST` | `/admin/dept-tool-approvals/{id}/approve` | Requires `scan_result.overall ∈ {pass, warn}`; flips tool to `approved` in one txn (`admin_approvals.py:109-132`) |
| `POST` | `/admin/dept-tool-approvals/{id}/reject` | Requires a comment; flips tool to `rejected` |

## Request flow

### Trace 1 — Gateway lifecycle: dept admin adds an MCP server

1. Dept admin clicks "enable Slack MCP" → UI posts to
   `POST /dept/mcp-selections` with `{authorized_resource_id,
   credential_mode}` (`dept_tools.py:361`).
2. Router checks the catalog row is `status='active'` and
   `resource_type='mcp_server'`, then calls
   `_assert_credential_config_safe()` to reject inline secrets
   (`dept_tools.py:373-390`).
3. `DeptGatewayManager.ensure_gateway(dept, created_by)`
   (`dept_gateway_manager.py:59`) — fast-path selects the existing active
   row. If absent: `pg_advisory_xact_lock` keyed on the dept serializes
   provisioning across replicas (`:92-96`), re-checks under the lock, then
   calls `AgentCoreGatewayClient.create_gateway(name=_safe_gateway_name(dept),
   roleArn=self._role_arn, protocolType="MCP",
   authorizerType="AWS_IAM")` and inserts the
   `department_gateways` row with `ON CONFLICT (department) DO UPDATE`
   (`:127-141`).
4. Router INSERTs the `department_mcp_selections` row with
   `ON CONFLICT (department, authorized_resource_id) DO UPDATE` — re-enables
   a previously-deprecating selection.
5. Router calls `mgr.sync_targets(dept)`. `sync_targets`
   (`dept_gateway_manager.py:175`) builds the **desired target set** from
   `_collect_desired_targets` (joins against MCP selections, skill
   selections, and dept tools where `status IN ('live','deprecating')`),
   lists the remote targets via `AgentCoreGatewayClient.list_targets`, and
   diffs: create missing, update existing, delete extra. Individual target
   failures are logged to `errors[]` so partial progress doesn't look like
   total failure (`:228-236`).
6. On success `last_synced_at` is stamped and the sync summary
   `{gateway_id, added, updated, removed, target_count, errors, ok}` is
   returned to the caller.

### Trace 2 — Runtime invoke: deployed agent calls a gateway tool

1. `configure_gateway` step ran at deploy time: orchestrator looked up
   `COALESCE(workspace.department, user.department)` and resolved the
   dept's `agentcore_gateway_id` (`build_orchestrator.py:462-487`). The
   gateway URL is baked into the runtime env as
   `AGENTCORE_GATEWAY_URL`.
2. On cold start, the generated entry_point calls
   `a2tw_runtime.gateway.tools.load_gateway_tools(allowlist=...)`. The
   allowlist is the set of `_unique_target_name(prefix, pretty, token)`
   keys pinned by the package builder — same hashing function the
   manager used when registering targets, so names always match
   (`dept_gateway_manager.py:757-766`; `gateway/tools.py:48-116`).
3. `load_gateway_tools` MCP-connects to `AGENTCORE_GATEWAY_URL`, calls
   `tools/list`, intersects with the allowlist, and wraps each surviving
   target as a Strands `@tool` (`gateway/tools.py:119-155`).
4. When the model calls the tool, the wrapper runs
   `client.call_tool(name, arguments)` inside `asyncio.wait_for(..., 10s)`.
   The MCP session's `WorkloadAccessToken` header is populated by
   AgentCore from the invocation context — the token is fetched via
   `a2tw_runtime.gateway.identity.get_user_access_token()`, which reads
   `BedrockAgentCoreContext.get_workload_access_token()` (`identity.py:26-62`).
5. AgentCore gateway verifies IAM auth + workload identity, looks up the
   target (Lambda / MCP / skill), and — for `per_user_oauth` / `per_user_secret`
   modes — substitutes the per-user credential referenced by the target's
   `credentialProviderConfigurations` (`dept_gateway_manager.py:775-799`).
6. Result (or a sanitized timeout / error string) is rendered to the
   model. Unhandled exceptions become strings rather than crashing the
   agent (`gateway/tools.py:146-151`).

## Extending this feature

**Add a new selection type** (e.g. "dept-enabled data source"):
1. Create `governance.department_<kind>_selections` with the same
   `status` / `deprecate_until` / paired-constraint shape as the MCP and
   skill tables.
2. Add a branch to `DeptGatewayManager._collect_desired_targets`
   (`dept_gateway_manager.py:271`) that emits the appropriate
   `targetConfiguration`.
3. Add `RESOURCE_KINDS` entry and branches in `_resolve_resource_meta` +
   `remove_resource` + the binding SQL in `tool_impact_report`
   (`:412-445`).
4. Add router endpoints under `dept_tools.py` mirroring
   `/dept/skill-selections`.

**Migrate a dept between gateways** (e.g. post-merger):
1. Mark the source `department_gateways` row `status='decommissioned'`.
2. Update `workspaces.workspaces.department` on the affected rows —
   `build_orchestrator._step_gateway` prefers workspace.department over
   user.department, so existing deploys follow (`build_orchestrator.py:462-473`).
3. Run `ensure_gateway` on the new dept; re-select the tools; call
   `sync_targets`. Old gateway's targets are untouched — still callable
   until the AgentCore resource is deleted manually.

**Share a gateway across departments** (if the topology ever flips again):
the `UNIQUE (department)` constraint is the block. You'd need a join
table `governance.department_gateway_memberships(department, gateway_id)`
and every `department_gateways` lookup (8 call sites) would need to join
through it. The build orchestrator's `_step_gateway` lookup is the most
sensitive — changing it changes the identity of "which gateway does this
deployed agent attach to".

## Gotchas

- **Per-dept, not per-deployment.** Before the Phase 3 session-012 flip,
  each deployment got its own gateway. Old code paths or tests that
  expect a 1:1 deployment→gateway mapping are stale; today it's
  workspace → dept → gateway (N:1:1).
- **Fail-closed on missing gateway.** `_step_gateway` refuses to deploy
  when the dept has no gateway row rather than lazy-creating one — dept
  admins own provisioning via the approval flow
  (`build_orchestrator.py:488-492`). A deploy that says "no AgentCore
  gateway for department X" means the dept admin has to add at least
  one MCP / skill / tool first.
- **Idempotent ensure, with a race guard.** `ensure_gateway` uses
  `pg_advisory_xact_lock` keyed on a SHA-256 slice of the department
  name (`dept_gateway_manager.py:769-772`). Without this, two dept-admin
  clicks arriving within the same second would both call
  `CreateGateway` and leak one.
- **Per-user identity injected at invoke time, not baked at build.**
  The gateway role and the AgentCore workload-identity context carry
  the user principal. Never try to store per-user credentials in
  `department_mcp_selections.credential_config` — the router rejects
  any key that normalizes to a known secret name (`dept_tools.py:77-131`,
  uses NFKC folding + whitespace stripping so a zero-width-space
  "api key" variant still matches).
- **Workspace-dept match.** The build orchestrator reads
  `COALESCE(w.department, u.department)` — workspace pinning wins so a
  user moving teams doesn't accidentally route their existing deploys
  through a different dept's approved toolset (`build_orchestrator.py:462-473`).
- **Confused-deputy on Lambda ARNs.** `dept_tools._assert_lambda_arn_allowed`
  checks shape then allowlists the 12-digit account. `validate_org_arn`
  from `a2tw_common.aws_arn_guard` is the shared kernel for the same
  check used by `tool_lambda_builder`, `kb_build_service`,
  `kendra_service` — every dept-admin-authored ARN that hits boto3 goes
  through it. Missing `A2TW_ORG_AWS_ACCOUNT_IDS` env = dev bypass with
  a WARNING; prod must set it.
- **Scan verdict is an explicit allowlist.** The approve endpoint
  accepts only `overall ∈ {'pass','warn'}`; missing key, `None`, or
  unknown value all fail closed. A previous draft used a denylist
  (`!= 'fail'`) which bypassed on empty scans
  (`admin_approvals.py:95-107`).
- **Sync errors are per-target, not all-or-nothing.** A single flaky
  target raises `errors[]` but the remainder still syncs. Check
  `result['ok']` — `False` means at least one target failed and a
  retry is warranted.
- **Removal mitigation choices.** `deprecate_with_window` tags the
  target `[DEPRECATING]` and keeps it live until `deprecate_until`;
  `remove_now` + `replace_with` hard-remove (DELETE for selections,
  soft `status='removed'` with `lambda_arn = NULL` for dept tools to
  preserve approval history but prevent stale lambda leakage);
  `notify_users_and_hold` records intent only — caller dispatches
  notifications (`dept_gateway_manager.py:610-693`).
