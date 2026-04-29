# AgentCore build pipeline

## Concept

The AgentCore build pipeline is the eight-step driver that turns a **signed
deployment package** into a running agent runtime on Amazon Bedrock AgentCore.
It runs every time a user posts `POST /api/v1/deployments/build` for a
proposal whose package is in state `signed`
(`services/deployment/app/routers/deployments.py:62-66`). The driver lives in
the `deployment` service (port 8005), owns the `deployments` schema, writes
resource mappings into the `harness` schema, and talks to nine boto3 clients
under `packages/a2tw_common/a2tw_common/clients/aws/`. Every step emits a
substep timeline of `begin / end / error / retry / success` rows into
`deployments.deployment_events`; the frontend tails that log as SSE so the
user sees real-time deploy progress without refreshing. Hard-fail steps
(`validate_and_scan`, `package`, `deploy`) abort the pipeline; soft-fail steps
(identity, gateway, policy, resources, post_deploy) continue on error and
append a warning to the final `agentcore_resources.warnings` array
(`build_orchestrator.py:128-133`).

## Data model

Three tables. Full schema lives in
`scripts/migrations/007_harness_schema.sql:15-30` +
`scripts/migrations/019_deployment_events.sql:20-37` +
`scripts/migrations/007_harness_schema.sql:205-218`.

### `deployments.deployments` — one row per build

| Column | Type | Purpose |
| --- | --- | --- |
| `id` | UUID | Deployment id returned to the client |
| `proposal_id` | UUID | Source `generator.system_proposals` row |
| `workspace_id` | UUID | Owning workspace |
| `user_id` | UUID | Initiator; level-2 users only see their own rows |
| `status` | `building \| deployed \| failed \| stopped` | Terminal states close the SSE stream |
| `current_step` | VARCHAR(50) | One of `BUILD_STEPS` (`build_orchestrator.py:107-116`) |
| `error` | TEXT | Populated only on hard-fail |
| `agentcore_resources` | JSONB | All AgentCore ids/arns + `warnings[]` |
| `checkpoint_step` | VARCHAR(64) | Last successfully-completed step; read by `run_from_step` |
| `retry_count` | INTEGER | Bumped on every `POST .../retry-from/{step}` |
| `started_at` / `completed_at` | TIMESTAMPTZ | Wall clock |

Columns `checkpoint_step` + `retry_count` were added in migration 019 so
retries can resume without re-provisioning AgentCore resources
(`019_deployment_events.sql:35-37`).

### `deployments.deployment_events` — append-only substep timeline

| Column | Type | Purpose |
| --- | --- | --- |
| `id` | UUID | Event row pk |
| `deployment_id` | UUID | FK to `deployments` with `ON DELETE CASCADE` |
| `step` | VARCHAR(64) | Parent step name (one of `BUILD_STEPS`) |
| `substep` | VARCHAR(128) | `begin \| end \| error \| retry \| done` |
| `level` | VARCHAR(16) | `info \| warn \| error \| success` |
| `message` | TEXT | Human-readable line the UI renders |
| `detail` | JSONB | Machine-readable payload (error class, ids, counts) |
| `created_at` | TIMESTAMPTZ | Wall clock |
| `sequence_num` | BIGSERIAL | Monotonic cursor for SSE resumption |

Indexed `(deployment_id, sequence_num)` so the SSE loop can tail with a
simple `WHERE sequence_num > :last ORDER BY sequence_num`
(`019_deployment_events.sql:32-33`).

### `harness.agentcore_resource_mappings` — A2TW to AgentCore id map

| Column | Type | Purpose |
| --- | --- | --- |
| `id` | UUID | PK |
| `resource_type` | VARCHAR(50) | `runtime \| gateway \| policy_engine \| memory \| workload_identity \| registry` |
| `a2tw_entity_type` | VARCHAR(50) | Usually `workspace` (orchestrator always writes `workspace`) |
| `a2tw_entity_id` | UUID | Entity the mapping points at |
| `agentcore_arn` | VARCHAR(512) | Synthesised from `resource_type` + id (`build_orchestrator.py:1028`) |
| `agentcore_id` | VARCHAR(128) | Raw AgentCore id |
| `status` | VARCHAR(20) | Defaults `active`; flipped by cleanup jobs |
| `created_at` / `updated_at` | TIMESTAMPTZ | Wall clock |

Every AgentCore resource the orchestrator creates writes one row here
via `_save_resource_mapping` (`build_orchestrator.py:1018-1040`).

## Key files

Service code:

- `services/deployment/app/main.py:49-62` — FastAPI factory; mounts
  `deployments`, `operations`, and `packages` routers under `/api/v1`.
- `services/deployment/app/routers/deployments.py` — the build, list, fetch,
  invoke, events, SSE, and retry-from endpoints.
- `services/deployment/app/routers/operations.py:14-28` — emergency-stop.
- `services/deployment/app/routers/packages.py` — the build then verify then
  sign pipeline that produces the package the deploy consumes.
- `services/deployment/app/services/build_orchestrator.py` — the eight-step
  driver (`DeploymentOrchestrator` + `emergency_stop`).
- `services/deployment/app/services/event_emitter.py:22-74` —
  `DeploymentEventEmitter.emit`; commits after every row so SSE readers see
  events immediately.
- `services/deployment/app/services/runtime_invoker.py` — `RuntimeInvoker`
  used by `POST /deployments/{id}/invoke`; reads `runtime_arn` from
  `agentcore_resources`.
- `services/deployment/app/services/agent_packager.py` — legacy fallback
  packager (`_step_package` ELSE branch at `build_orchestrator.py:617-656`).
- `services/deployment/app/services/package_builder.py` — builds the signed
  package that the pipeline actually deploys.
- `services/deployment/app/services/framework_adapters.py`,
  `template_engine.py`, `render_context.py`, `skill_resolver.py` — the
  template rendering layer that `package_builder.py` drives.
- `services/deployment/app/services/eval_runner.py` — the eval gate invoked
  by step 1.

AgentCore clients (all wrap boto3 via `AWSClientBase` —
`packages/a2tw_common/a2tw_common/clients/aws/_base.py:23-67`):

- `agentcore_runtime.py` — `AgentCoreRuntimeClient`; wraps both
  `bedrock-agentcore` (data plane: `invoke_agent_runtime`, `stop_runtime_session`)
  and `bedrock-agentcore-control` (control plane:
  `create_agent_runtime`, `create_agent_runtime_endpoint`, `get_agent_runtime`).
- `agentcore_gateway.py` — create/list/delete gateways + targets; A2TW only
  reads the existing per-dept gateway (Phase 3) rather than creating one per
  deploy.
- `agentcore_policy.py` — `create_policy_engine`, `create_policy` (Cedar).
- `agentcore_identity.py` — `create_workload_identity`, token exchange.
- `agentcore_memory.py` — `create_memory` + batch record CRUD.
- `agentcore_registry.py` — `create_registry` + `create_record` with the
  `CUSTOM` descriptor shape the orchestrator uses at
  `build_orchestrator.py:963-968`.
- `agentcore_evaluations.py` — evaluator + online-eval-config CRUD (used
  indirectly by the eval gate).
- `bedrock_guardrails.py` — `BedrockGuardrailsClient` for content evaluation.
- `bedrock_models.py` — `BedrockModelsClient` for model catalog lookups.

Migrations:

- `scripts/migrations/007_harness_schema.sql` — creates
  `deployments.deployments` and `harness.agentcore_resource_mappings`.
- `scripts/migrations/016_deployment_packages.sql` — the signed-package table
  step 6 reads.
- `scripts/migrations/019_deployment_events.sql` — the event timeline +
  `checkpoint_step` + `retry_count` columns.
- `scripts/migrations/022_department_gateway_and_tools.sql:31-48` —
  `governance.department_gateways` table that step 3 reads.
- `scripts/migrations/024_one_package_per_proposal.sql` — the uniqueness
  constraint that makes the `WHERE proposal_id = :pr` lookup in step 6 safe.

## API surface

All endpoints are under `/api/v1` and require an authenticated user
(`Depends(get_current_user)`). Write endpoints additionally call
`require_write_permission(user, "deployments", "manage")`.

### Build & lifecycle (router: `routers/deployments.py`)

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/deployments/build` | Kicks off a build for a signed package. Returns 202 with the `deployment_id` after inserting the `building` row; the 8-step pipeline runs in an `asyncio.create_task`. (`deployments.py:22-114`) |
| `GET` | `/deployments` | List deployments. Level-2 users see only their own (`deployments.py:117-129`). |
| `GET` | `/deployments/{id}` | Fetch one deployment row (`deployments.py:132-146`). |
| `POST` | `/deployments/{id}/invoke` | Call the deployed runtime — delegates to `RuntimeInvoker.invoke` (`deployments.py:224-242`). |
| `POST` | `/deployments/{id}/emergency-stop` | Stop a running runtime session (`routers/operations.py:14-28`). |

### Events & retry (router: `routers/deployments.py`)

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/deployments/{id}/events?since=&limit=` | Cursor-paginated fetch of the event timeline (`deployments.py:307-331`). Frontend uses this to populate the backlog before opening SSE. |
| `GET` | `/deployments/{id}/events/stream?since=` | SSE stream. Terminates on terminal state (`deployed \| failed \| stopped`) or client disconnect; emits `: keep-alive` every ~15s to defeat proxy idle timeouts (`deployments.py:334-395`). |
| `POST` | `/deployments/{id}/retry-from/{step}` | Resume from the given step, reusing any `agentcore_resources` already written. Rejects unknown steps with 422 (`deployments.py:398-420`). |

### Eval gate (router: `routers/deployments.py`)

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/deployments/eval` | Run pre-deploy eval standalone (no build) (`deployments.py:149-167`). |
| `GET` | `/deployments/eval/{eval_run_id}` | Fetch eval result + per-metric detail (`deployments.py:170-221`). |

### Package review (router: `routers/packages.py`)

Not part of the 8-step pipeline but feeds it. Full surface documented in
`docs/features/deployment-packages.md`; the load-bearing endpoints for
this feature are `POST /api/v1/packages/build`, `.../verify`, and
`.../sign` — only `signed` packages can reach `POST /deployments/build`
(`routers/deployments.py:36-66`).

## Request flow

The client posts `POST /api/v1/deployments/build` with a `proposal_id` +
`workspace_id`. The route handler (`routers/deployments.py:22-114`) verifies
the proposal's package is in state `signed`, then:

1. Constructs a `DeploymentOrchestrator` bound to the request-scoped session.
2. Calls `create_build_record` (`build_orchestrator.py:184-221`) which
   inserts the `building` row, binds a fresh `DeploymentEventEmitter`, and
   emits the first `begin` event for `validate_and_scan`.
3. Returns the record with HTTP 202 so the client can immediately navigate
   to the live-detail page and open the SSE stream.
4. Spawns `_run_pipeline_background` (`deployments.py:87-113`) as an
   `asyncio.create_task` with a **fresh** `AsyncSession` from
   `app.state.session_factory` — the request session closes as soon as the
   202 returns.

The background task drives `_run_steps` (`build_orchestrator.py:321-400`),
which iterates `BUILD_STEPS[start_index:]`. For each step:

- Update `current_step` on the deployment row
  (`build_orchestrator.py:339-340`).
- Emit `substep="begin"` (`:341`).
- Call the step handler.
- On success, emit `substep="end", level="success"` and advance
  `checkpoint_step` (`:376-380`) so a future retry starts from the next step.
- On exception, emit `substep="error", level="error"` with the exception
  class in `detail`. If the step is in `HARD_FAIL_STEPS`, mark the deploy
  `failed` and return (`:358-367`). Otherwise append to `warnings[]` and
  continue (`:368-372`).

When all steps finish, set `status=deployed`, write `warnings` into
`agentcore_resources`, and emit `substep="done"` with a final summary
(`:382-399`). The route handler's post-pipeline code then flips the
matching `deployment_packages` row to `status='deployed'`
(`deployments.py:96-102`).

### Step 1 — `validate_and_scan` (HARD_FAIL, `build_orchestrator.py:404-430`)

- Fetches the proposal from `generator.system_proposals`; raises if status
  not in `('confirmed', 'draft')`.
- Stashes the row under `record["_proposal"]` for later steps.
- Calls `run_eval_gate(session, workspace_id, proposal_id, triggered_by)`
  which runs the 10 safety probes + config check. If `passed=False`, raises
  with the joined failure list, which `_run_steps` catches and marks the
  deployment `failed`.

Emits: `begin` then `error` (if raises) or `end + success`.

### Step 2 — `configure_identity` (SOFT_FAIL, `:445-452`)

- Generates a name `a2tw_ws_<workspace[:8]>_<deployment[:8]>` via
  `_safe_name` (`:432-443`).
- Calls `AgentCoreIdentityClient.create_workload_identity(name=...)` which
  hits the control-plane API `CreateWorkloadIdentity`
  (`agentcore_identity.py:43-57`).
- Stores the returned `workload_identity_id` under
  `agentcore_resources.workload_identity_id` and writes a
  `workload_identity` row into `harness.agentcore_resource_mappings`.

Soft-fail: a failure here logs a warning and continues — the runtime can
still be created, just without a dedicated workload identity.

### Step 3 — `configure_gateway` (SOFT_FAIL, `:454-500`)

- Resolves the deployment's department via a join on
  `workspaces.workspaces w JOIN identity.users u` preferring
  `w.department` over `u.department` (so user-dept changes don't break
  deploys).
- Reads `governance.department_gateways` for the active row; raises if
  missing with an actionable message ("Ask your dept admin to add an MCP,
  skill, or tool to provision one"). This is the **Phase 3 flip**: the
  old behaviour was per-deployment gateways created via
  `AgentCoreGatewayClient.create_gateway`; now deploys share the per-dept
  gateway the dept-admin workstation manages.
- Records `gateway_id` and `gateway_scope="department"` in resources and
  saves the mapping.

### Step 4 — `configure_policy` (SOFT_FAIL, `:522-544`)

- Creates a policy engine via
  `AgentCorePolicyClient.create_policy_engine(name=...)` which hits
  `CreatePolicyStore` on the control plane
  (`agentcore_policy.py:59-67`).
- Reads mandatory guardrail configs from `guardrails.guardrail_configs`
  `WHERE is_mandatory = TRUE` and calls `create_policy` per row
  (`agentcore_policy.py:82-101`). The returned ids are appended to
  `agentcore_resources.policy_ids[]`; individual failures log and
  continue so one broken guardrail doesn't break the whole step.

### Step 5 — `bind_resources` (SOFT_FAIL, `:546-556`)

- Creates a memory store via
  `AgentCoreMemoryClient.create_memory(name=..., eventExpiryDuration=365)`
  (`agentcore_memory.py:52-58`). 365 days is the AgentCore max.
- Writes `memory_id` + resource mapping.

Note: KB binding is out of scope for the orchestrator — knowledge bases
are bound via the package builder's rendered config, not an AgentCore API.

### Step 6 — `package` (HARD_FAIL, `:558-683`)

The most complex step. The path:

1. Look up the signed package: `SELECT … FROM deployments.deployment_packages
   WHERE proposal_id = :pid AND status IN ('signed', 'deployed')`
   (`:588-595`).
2. If found + `settings.packages_bucket` is configured, call
   `_bundle_signed_package(bucket, pkg_id)` (`:685-781`). This:
   - Paginates `ListObjectsV2` under `packages/{pkg_id}/`.
   - Builds a zip preserving the in-package paths (`src/`, `configs/`,
     `artifacts/`).
   - Writes a root-level `entry_point.py` shim that re-exports
     `src.entry_point.app` + `handle` (`_ENTRY_SHIM`, `:52-62`).
   - Writes a root-level `requirements.txt` with `strands-agents`,
     `strands-agents-tools`, `bedrock-agentcore`, `boto3` (`_REQUIREMENTS_TXT`,
     `:74-79`). AgentCore runs `pip install -r requirements.txt` during
     provisioning before it imports the code.
   - Vendors the `a2tw_runtime` package source via
     `_a2tw_runtime_source_root()` (`:82-104`) — the SDK is not on pypi so
     we ship its source into the zip root.
3. If no signed package exists, falls back to the legacy `AgentPackager`
   path with a loud warning (`:623-656`). This path is known to produce
   broken bundles in production and only exists so ad-hoc deploys don't
   hard-fail.
4. Uploads the zip to `s3://{deployment_artifacts_bucket}/deployments/{id}/agent-bundle.zip`
   via `boto3` in the default executor (`:662-678`).
5. Calls `_step_package_register_runtime` (`:792-886`) which:
   - Resolves the runtime role ARN in precedence order
     `proposal.architecture.runtime_config.runtime_role_arn` then
     `settings.agentcore_role_arn` then hard-coded fallback
     `arn:aws:iam::177873418135:role/a2tw-agentcore-runtime-role`
     (`:805-815`).
   - Calls `AgentCoreRuntimeClient.create_runtime(…)` with
     `codeConfiguration.code.s3`, `runtime: PYTHON_3_12`,
     `entryPoint: ["entry_point.py"]`, and
     `networkMode: PUBLIC`. If botocore rejects the shape (older SDK)
     it falls back to `_make_api_call("CreateAgentRuntime", …)`
     (`:850-867`).
   - Records `runtime_id`, `runtime_arn`, `runtime_role_arn`, and
     `runtime_role_source`; saves a `runtime` resource mapping.

Emits subgroup detail in the `error` substep when it fails — runtime
creation failure is the most common hard-fail and the `error_type` in the
payload is the first thing you check in CloudWatch.

### Step 7 — `deploy` (HARD_FAIL, `:888-939`)

- Polls `AgentCoreRuntimeClient.get_runtime(agent_runtime_id=...)` every
  10s up to 18 times (~3 min) waiting for `status=READY`
  (`:905-919`). Terminal statuses `FAILED/DELETING/DELETED` break the loop.
- Once `READY`, calls
  `create_runtime_endpoint(agent_runtime_id=runtime_id, name=ep_name)` —
  `CreateAgentRuntimeEndpoint` provisions the actual microVM
  (`:922-932`).
- Records `endpoint_id` + `endpoint_arn` + flips
  `agentcore_resources.status="provisioned"` and `deployed_at` to now.

### Step 8 — `post_deploy` (SOFT_FAIL, `:941-980`)

- Creates a registry via `AgentCoreRegistryClient.create_registry(name=...)`
  (`agentcore_registry.py:50-77`).
- Calls `create_record` with `descriptorType="CUSTOM"` and an inline JSON
  body describing the deployment (deployment_id, workspace_id, proposal_id,
  runtime_id, topology, agent_count) (`:963-968`). Using `CUSTOM` avoids
  pinning us to the A2A / MCP agent-card schemas.
- Records `registry_id`. Any failure here logs but doesn't fail the deploy
  — discovery is a nice-to-have.

After step 8 `_run_steps` emits the final `post_deploy / done / success`
event and commits `status="deployed"` — the SSE stream's
`WHERE status IN ('deployed', 'failed', 'stopped')` guard then fires its
`event: end` chunk and closes.

### Emergency stop

`POST /deployments/{id}/emergency-stop` calls `emergency_stop`
(`build_orchestrator.py:1043-1080`). It reads the deployment row,
extracts `runtime_id` from `agentcore_resources`, calls
`AgentCoreRuntimeClient.stop_session(session_id=deployment_id)` (maps to
`stop_runtime_session` on boto3) inside a try/except so a missing session
doesn't block the DB flip to `status='stopped'`. Idempotent — calling it
on an already-stopped deployment is a no-op.

### Retry-from-step

`POST /deployments/{id}/retry-from/{step}` calls `run_from_step`
(`build_orchestrator.py:252-319`). It:

1. Validates `step in BUILD_STEPS` (422 otherwise).
2. Loads the existing row + `agentcore_resources` map + `retry_count`.
3. Bumps `retry_count`, clears `error`, sets `status='building'` +
   `current_step=start_from`.
4. Emits `substep="retry"` with the new `retry_count` in `detail`.
5. Calls `_run_steps(record, start_from=step)` — which reuses
   `agentcore_resources` rather than re-creating AgentCore resources.

## Extending this feature

**Add a new step.** Append the name to `BUILD_STEPS`
(`build_orchestrator.py:107-116`), classify it as
`HARD_FAIL_STEPS` or `SOFT_FAIL_STEPS` (`:128-133`), add the handler
coroutine, and wire it into the `step_handlers` dict in `_run_steps`
(`:324-333`). Front-end timeline labels live in the step-name then label map
in the detail page — update that too so the substep rows get a readable
heading. No migration needed unless the step introduces new columns on
`agentcore_resources`; that map is JSONB and the orchestrator writes
arbitrary keys.

**Change the order.** Re-order `BUILD_STEPS`. Beware data dependencies:
`_step_package` reads `agentcore_resources.memory_id` + `policy_ids` and
`_step_deploy` reads `runtime_id` + `gateway_id`. If you move `package`
ahead of `bind_resources` the memory won't be bound when the template
renders.

**Add a new AgentCore API client.** Drop the file under
`packages/a2tw_common/a2tw_common/clients/aws/`, subclass
`AWSClientBase` (`_base.py:23-67`) with the service name, re-export from
`a2tw_common/clients/aws/__init__.py:3-23`. Follow the existing pattern:
async public methods that delegate to `self._call("method_name", **kwargs)`
so the threadpool offload is free. Add an instance to
`DeploymentOrchestrator.__init__` (`build_orchestrator.py:144-160`) so
step handlers can reach it.

**Add a new substep event.** Call
`self._emit(step, message, substep="your_name", level=..., detail={...})`
inside any step handler. `level` is `info | warn | error | success`; the
frontend colours the row accordingly. Don't forget a matching test: unit
tests for new substeps belong in
`services/deployment/tests/unit/test_build_orchestrator.py`.

**Change gateway scope back to per-deployment.** Delete the DB lookup in
`_step_gateway` (`:464-492`) and restore a `create_gateway` call. The
router already has everything it needs to migrate; you would also need to
add a `gateway_id` cleanup path to the workspace-delete flow, which the
per-dept path doesn't need.

## Gotchas

**Async engine per call — not cached at module scope.** Phase 2 learning.
If you cache `create_async_engine(...)` at import time, it binds to whatever
event loop first imports the module — and FastAPI's worker loop is usually
different. The fix is the per-call pattern used in `main.py:22-34`:
`create_engine_with_defaults` runs inside `lifespan()` and the session
factory is stored on `app.state.session_factory`. The background
pipeline task always calls `async with session_factory() as bg_session`
(`deployments.py:88`) so it gets a session bound to the running loop.

**Optimistic locking on status transitions.** Signing uses a `WHERE status
<> 'signed'` clause and checks `result.rowcount == 0`
(`routers/packages.py:533-547`). Deploy transitions use the same pattern
implicitly — the background task is the only writer for `status`
after the row is created, so two concurrent builds for the same deployment
id is not possible (the POST handler inserts then schedules the task
atomically within the request).

**Per-dept gateway (Phase 3 flip).** Until Phase 3, every deploy created
its own gateway and bound tool targets. Now every department gets one
shared gateway provisioned when the dept admin adds their first MCP /
skill / tool. The orchestrator **reads** — never creates — and
hard-fails closed if no gateway row exists
(`build_orchestrator.py:488-492`). If a deploy fails at step 3 with
"Department X has no AgentCore gateway", the fix is not in this service —
the dept admin needs to provision on the workstation page.

**SSE `X-Accel-Buffering: no`.** The event stream sets
`X-Accel-Buffering: no` + `Cache-Control: no-cache`
(`deployments.py:391-395`). Without the first header, nginx (and any
proxy that honours it) buffers the response body and the user sees a
frozen timeline until the deploy finishes. Without the second, the
browser may aggressively cache the stream response. The 15-second
keep-alive comment is the belt to the header's braces — some ALBs don't
honour the header and will idle-kill anything quiet for 60s.

**Emergency-stop idempotence.** `emergency_stop`
(`build_orchestrator.py:1043-1080`) always returns `200 OK` with the row
flipped to `stopped`, regardless of whether the AgentCore session was
actually running. Calling `stop_runtime_session` on a missing session
raises; we swallow that (`:1066-1067`). This lets the UI's Stop button
be safely mashed without needing to track whether the runtime is still
invokable.

**Mapping cleanup on workspace delete.** `harness.agentcore_resource_mappings`
is **not** cascaded from workspace delete — there's no FK back to
`workspaces.workspaces`. A workspace delete that doesn't walk this table
first leaks AgentCore resources (memory stores, policy engines, runtimes)
that keep costing money. The fix is to walk `WHERE a2tw_entity_type =
'workspace' AND a2tw_entity_id = :wid` and call the matching delete on
each resource_type before dropping the workspace row. There is currently
no single orchestrator method that does this — it's the open work item
for the workspace-delete feature.

**`runtimeSessionId` length normalization.** AgentCore rejects session ids
outside `33..100` chars with `ValidationException`. Our deployment ids are
36 chars (fine), but callers of `RuntimeInvoker.invoke` often pass short
ids like `a2tw-<pkg>-<nonce>` (~16 chars). `_normalize_session_id`
(`agentcore_runtime.py:26-40`) pads deterministically so the same raw id
always maps to the same server-side session — multi-turn continuity
depends on this.

**Legacy `AgentPackager` fallback is known-broken.** Step 6's ELSE branch
(`build_orchestrator.py:617-656`) runs when no signed package exists. It
produces bundles missing the `a2tw_runtime` source and has model-id drift
vs the package builder. The warning log is loud on purpose — if you see
`"No signed package for proposal … — falling back to legacy AgentPackager"`
in CloudWatch, the user bypassed the package-review flow and the deploy
will probably fail at cold start. Don't rely on this path; it exists only
so ad-hoc deploys don't hard-fail immediately.

**Step 6 runtime creation soft-fails but produces a fake runtime id.**
`_step_package_register_runtime` catches exceptions from
`create_agent_runtime` and synthesises a `rt-<dep[:16]>` id
(`build_orchestrator.py:876-878`). Step 7's `runtime_id.startswith("rt-")`
check then skips the polling + endpoint creation (`:901`), but because
`_step_package` is in `HARD_FAIL_STEPS`, the pipeline should have
already aborted. The two-layer belt-and-suspenders is deliberate — if
you ever demote `package` to soft-fail, step 7 will still skip cleanly
instead of trying to poll a nonexistent runtime.
