# Tool Studio

## Concept

Tool Studio is the dept-admin surface for authoring the Lambda-backed tools
their department exposes through its AgentCore gateway. A single row in
`tools.tools` is paired with an S3 workspace, edited either through a
Strands-driven coding agent (NL to code), through the in-browser Monaco
editor, or by dropping a pre-built zip. When the admin hits **Commit &
deploy**, the workspace is snapshotted into `tools.tool_code_artifacts` and
a dedicated CodeBuild project — `a2tw-tool-lambda-build` — installs
dependencies, rebuilds the zip, and upserts the target Lambda function
(`a2tw-dept-tool-<tool_id>`). The feature sits in front of three
downstream flows: the Playground (sync invoke for smoke tests), the
dept-tool approval workflow (`governance.dept_tool_approval_requests`),
and optional global-admin promotion into the shared catalog. All three
parts — coding agent, editor, CodeBuild deploy — share the same tool row
via the `tool → owner → user.department` authorization spine enforced by
`a2tw_common.dept_scope.assert_owner_dept_scope`.

## Data model

Schema `tools` holds every row in the authoring pipeline; `governance`
holds the dept-scoped publication + approval state.

- `tools.tools` — the durable tool identity. Created via
  `POST /api/v1/tools` (`services/core_domain/app/routers/tools.py:13`).
  `owner_id` is the spine for dept scoping; `status` is the global
  approval lifecycle ENUM
  `draft|pending_approval|approved|published|delisted`
  (`scripts/migrations/012_tools_schema.sql:37`). The `tool_type` enum was
  extended with `lambda` in migration 020
  (`scripts/migrations/020_dept_admin_workstation.sql:462`).
- `tools.tool_versions` — per-commit snapshot of `definition`,
  `input_schema`, `output_schema`. Unique on `(tool_id, version_number)`
  (`012_tools_schema.sql:101`). Created in two places: initial row from
  `ToolService.create_tool`
  (`services/core_domain/app/services/tool_service.py:48`) and on commit
  by the coding agent when the caller doesn't supply a `version_id`
  (`services/system_generator/app/services/coding_agent_engine.py:571`).
- `tools.tool_approvals` — global approval audit log, FK'd to
  `tool_versions` (`012_tools_schema.sql:117`).
- `tools.tool_code_artifacts` — one row per committed zip. Columns:
  `source` (ENUM `coding_agent|manual_edit|zip_upload`), `runtime`,
  `handler`, `s3_bucket`, `s3_key`, `source_sha256`, `size_bytes`,
  `file_manifest` (JSONB), `requirements_txt` (TEXT), `version_id` (FK).
  `CHECK size_bytes <= 262144000` (250 MiB, Lambda unzipped limit)
  (`020_dept_admin_workstation.sql:283`). Runtime CHECK pins
  `python3.11/3.12/3.13` and `nodejs20.x/22.x`.
- `tools.tool_lambda_deployments` — CodeBuild + Lambda state machine.
  `status` ENUM `pending|building|deploying|succeeded|failed|cancelled`.
  Partial unique index `uq_tld_in_flight` on `(tool_id, artifact_id) WHERE
  status IN ('pending','building','deploying')` stops two concurrent
  deploys of the same artifact from racing into the same function
  (`020_dept_admin_workstation.sql:339`).
- `tools.tool_coding_sessions` — S3-backed coding workspace. Has a
  defence-in-depth CHECK constraint `workspace_s3_prefix =
  'tool-coder/' || id::text` so no row can reference another session's
  prefix (`020_dept_admin_workstation.sql:369`).
- `tools.tool_coding_messages` — append-only chat log;
  `role IN ('user','assistant','tool_result','system')`.
- `tools.tool_test_runs` — Playground invoke history (see
  `playground.md`), FK'd to a deployment.
- `governance.department_tools` — dept-owned Lambda tool row, separate
  from `tools.tools`. Status lifecycle `draft → pending_approval →
  approved → live` with `rejected` rework branch
  (`services/core_domain/app/routers/dept_tools.py:846`).
- `governance.dept_tool_approval_requests` — one row per submission with
  `scan_result` (JSONB) pre-populated by `dept_tool_scanner.scan_dept_tool`.
- `governance.dept_tool_removal_audit` — decommission trail written by
  `DeptGatewayManager.remove_resource`.

## Key files

Authoring (core_domain):

- `services/core_domain/app/routers/tools.py` — base tool CRUD +
  global-admin approval (`/tools/{id}/submit|approve|reject`).
- `services/core_domain/app/routers/dept_tools.py` — dept-scoped
  `/dept/tools` CRUD, `POST /submit` which runs the pre-approval scan
  (`:808`), `POST /publish` which flips status to `live` and calls
  `DeptGatewayManager.sync_targets` (`:886`).
- `services/core_domain/app/routers/admin_approvals.py` — global-admin
  queue `/admin/dept-tool-approvals`; approve gate at `:100` rejects any
  request whose `scan_result.overall` isn't `pass` or `warn`.
- `services/core_domain/app/services/tool_service.py` — SQL on
  `tools.*`; creates v1 `tool_versions` row on tool create (`:48`).
- `services/core_domain/app/services/dept_tool_scanner.py` — deterministic
  pre-approval checks (ARN shape, schema shape, env-var name heuristics).

Coding agent (system_generator):

- `services/system_generator/app/routers/tool_coder.py` — dept-admin
  routes under `/api/v1/tool-coder/*`. Every route asserts dept scope via
  the tool-owner join (`:60`, `:78`) before touching S3 or the DB.
- `services/system_generator/app/services/coding_agent_engine.py` —
  Strands `Agent` with `SlidingWindowConversationManager(window_size=30)`
  and `callback_handler=None` (`:242`). `MAX_ARTIFACT_BYTES = 250 * 1024
  * 1024` and `MAX_ZIP_DECOMPRESSION_RATIO = 200` live at the top
  (`:58`, `:62`). `commit_artifact` auto-creates a `tool_versions` row if
  the caller didn't pass one (`:571`).
- `services/system_generator/app/services/coding_agent_tools.py` — four
  Strands tools (`list_files`, `read_file`, `write_file`, `delete_file`)
  + `run_static_check`. `validate_workspace_path` (`:67`) enforces
  extension allowlist, path traversal, and dotfile ban.

Deploy (deployment):

- `services/deployment/app/routers/tool_lambda.py` — `/tool-deploy/*`
  routes. SSE stream at `:156` polls `refresh_deployment` every 3s for up
  to 15 minutes.
- `services/deployment/app/services/tool_lambda_builder.py` —
  `ToolLambdaBuilder.start_build` is the main entrypoint (`:128`).
  Deterministic function name `a2tw-dept-tool-<tool_id>` (`:73`).
  Role-ARN validation via `validate_org_arn` (`:84`). Env-var secret
  heuristic at `:196` rejects names like `DB_PASSWORD` unless the value
  is an ARN.
- `services/deployment/codebuild/tool-lambda-buildspec.yml` — the
  CodeBuild buildspec. Installs deps (pip / npm), copies source over
  deps so user code wins on conflict (`:63`), `aws lambda
  create-function | update-function-code` via `jq`-assembled
  `--cli-input-json` payloads (`:80`, `:104`).

Frontend:

- `frontend/packages/user-portal/src/features/dept/DeptWorkstationPage.tsx`
  — one-page workstation with three tabs. Tool Studio tab at `:395`;
  Monaco is pinned to a CDN path via `loader.config` (`:67`) so we don't
  ship ~20 MB of worker assets. Handler regex at `:583` mirrors the
  backend validator.

## API surface

Core-domain routes are mounted under `/api/v1`; deployment routes sit
behind the same ALB target under `/api/v1`.

Base tool CRUD (any user):

- `POST /tools` — create draft.
- `GET /tools`, `GET /tools/{id}`, `PATCH /tools/{id}`.
- `GET /tools/marketplace` — UNION of `tools.tools` and catalog-imported
  `governance.authorized_resources` (`tool_service.py:279`).
- `POST /tools/{id}/submit|approve|reject` — global approval pair.

Dept-scoped tool management (`require_dept_admin`):

- `GET|POST /dept/tools`, `PATCH /dept/tools/{id}`.
- `POST /dept/tools/{id}/submit` — runs `dept_tool_scanner`; 400s on
  `fail`.
- `POST /dept/tools/{id}/publish` — only from `approved`; triggers
  `sync_targets` to register the Lambda as a gateway target.
- `GET /dept/tools/{id}/impact`, `DELETE /dept/tools/{id}` — impact
  preview + mitigation-mode removal.

Global-admin approval queue:

- `GET /admin/dept-tool-approvals?status=pending|all`.
- `POST /admin/dept-tool-approvals/{id}/approve|reject`.

Coding agent (`require_dept_admin`):

- `POST /tool-coder/sessions` → `tools.tool_coding_sessions` row.
- `GET /tool-coder/sessions/{id}`, `GET /.../messages`.
- `POST /.../stream` — SSE event types `chunk`, `done`, `error`.
- `PATCH /.../files` — Monaco save (512 KB/file cap).
- `POST /.../upload-zip` — 50 MB cap, zip-bomb defence.
- `POST /.../commit` — snapshot → `tool_code_artifacts`.

Tool deploy (`require_dept_admin`):

- `POST /tool-deploy/deployments` → CodeBuild StartBuild.
- `GET /tool-deploy/deployments/{id}` — one-shot refresh.
- `GET /tool-deploy/deployments/{id}/stream` — SSE poll loop.

## Request flow

Trace: dept admin opens coding session → LLM writes code → user edits
in Monaco → saves artifact → clicks deploy → CodeBuild runs → Lambda
published → dept gateway sync registers target.

```
 1. Frontend: DeptWorkstationPage tab 2 → ToolStudio picks tool_id
 2. POST /tool-coder/sessions { tool_id }
      router tool_coder.py:102 → assert_owner_dept_scope (tool → user.dept)
      engine.create_session → INSERT tools.tool_coding_sessions
        workspace_s3_prefix = tool-coder/<session_id>/   (CHECK-enforced)
 3. POST /tool-coder/sessions/{sid}/stream { content }
      engine.stream_message → persist user msg → Strands Agent
        tools: list_files / read_file / write_file / delete_file
        each call: validate_workspace_path → boto3 S3 GET/PUT
      SSE: event: chunk  (assistant text deltas)
      On done → INSERT assistant msg; UPDATE last_message_at
 4. User opens Monaco panel, edits handler.py locally
      PATCH /tool-coder/sessions/{sid}/files { path, content }
      engine.write_file → S3 PUT under workspace prefix
      (alternate path: Upload zip → engine.upload_zip → _wipe_prefix → S3 PUT each entry)
 5. POST /tool-coder/sessions/{sid}/commit { runtime, handler, source }
      engine.commit_artifact:
        - collect S3 workspace objects
        - sha256 + build in-memory zip
        - S3 PUT tool-artifacts/<artifact_id>/source.zip
        - auto-INSERT tools.tool_versions if version_id is None  (Phase-4 FK gate)
        - INSERT tools.tool_code_artifacts
        - UPDATE tool_coding_sessions.status = 'committed'
 6. Frontend: onCommitAndDeploy → POST /tool-deploy/deployments
      ToolLambdaBuilder.start_build:
        - SELECT artifact → re-validate runtime + handler regex
        - validate_org_arn(execution_role_arn)
        - env-var secret heuristic on lambda_env
        - INSERT tool_lambda_deployments (status='pending')
        - codebuild.start_build(
            projectName=a2tw-tool-lambda-build,
            sourceLocationOverride=<artifact bucket>/<artifact key>,
            environmentVariablesOverride=[DEPLOYMENT_ID, LAMBDA_*, OUTPUT_*]
          )
        - UPDATE status='building', codebuild_build_id=<buildId>
 7. CodeBuild runs tool-lambda-buildspec.yml:
      install → aws s3 cp artifact zip → unzip
      build   → pip install -r requirements.txt (or npm install)
              → cp src over deps → zip → s3 cp built zip to OUTPUT bucket
      post_build → jq-assemble CLI JSON →
                   lambda create-function OR update-function-code
                   → echo FN_ARN → s3 cp function_arn.txt
 8. Frontend: GET /tool-deploy/deployments/{id}/stream
      refresh_deployment every 3s:
        - codebuild.batch_get_builds → map CodeBuild status to enum
        - on SUCCEEDED: s3.get_object(function_arn.txt)
        - UPDATE tool_lambda_deployments (status, lambda_function_arn,
                                          logs_tail, deployed_at)
      SSE: event: status | done
 9. Dept admin publishes the corresponding governance.department_tools row
      POST /dept/tools/{id}/publish →
        UPDATE status = 'live'
        DeptGatewayManager.sync_targets(dept)
          → AgentCore UpdateGateway: registers Lambda ARN as a target
        Gateway now serves this tool to every agent deployed under the dept.
```

## Extending this feature

**Add a new tool language.** Four places must agree on the runtime
string.
1. Extend `SUPPORTED_RUNTIMES` in
   `services/system_generator/app/services/coding_agent_engine.py:99`.
2. Extend `_ALLOWED_RUNTIMES` in
   `services/deployment/app/services/tool_lambda_builder.py:59`.
3. Widen `chk_tool_code_artifact_runtime` in
   `scripts/migrations/020_dept_admin_workstation.sql:284` via a new
   migration (the CHECK is not an ENUM, so a plain ALTER TABLE … DROP
   CONSTRAINT + ADD works).
4. Add an install branch in `codebuild/tool-lambda-buildspec.yml` so
   deps install for the new language, and widen `_ALLOWED_SUFFIXES` in
   `coding_agent_tools.py:51` so the editor accepts the new source
   extensions.

**Add a new approval step.** The approval lattice has three independent
ladders — don't conflate them. For dept tools, insert the new gate
inside `POST /dept/tools/{id}/submit`
(`services/core_domain/app/routers/dept_tools.py:770`) between the scan
and the `INSERT dept_tool_approval_requests`, or chain an inter-stage
row in `governance` with its own scanner. For the global catalog path
(`tools.tool_approvals`), add the gate in
`ToolService.submit_for_approval` (`tool_service.py:190`). Keep the
scanner output in `scan_result` JSONB so the admin UI renders the new
check without a schema change.

**Add a new test-run type.** `tools.tool_test_runs` is already generic
— `status` is the `test_run_status` ENUM
(`running|succeeded|failed|timed_out`) and `request_payload` is JSONB
capped at 256 KB. If the new run type needs a distinct invoker, add a
new router under `services/deployment/app/routers/` (mirror
`tool_playground.py`) and write rows with a discriminator inside
`request_payload` or a new column via migration. The Playground SSE
stream pattern in `tool_lambda.py:156` is the idiomatic template — one
background poll, terminal-state break, 15-minute timeout cap.

## Gotchas

- **CodeBuild, not direct zip (by design).** The first pass wanted to
  skip CodeBuild and `lambda.update-function-code` straight from the
  deployment service. Two reasons we didn't: (1) dependency install —
  `requirements.txt` and `package.json` expand inside CodeBuild's
  controlled environment; the deployment service doesn't hold a pip
  sandbox. (2) audit trail — every dept-admin deploy leaves a
  CloudWatch log group + an S3 copy of the built zip at
  `tool-builds/<deployment_id>/lambda.zip`, which is what Security will
  ask for when a tool misbehaves. Cost is ~90s of build time per deploy.
- **Auto-create `tool_versions` on commit.** Phase 4's deploy flow
  requires a NOT NULL `version_id`. The coding agent originally accepted
  a nullable `version_id` at commit time, which meant the first deploy
  after a fresh session 500'd on an FK-null. Fix lives at
  `coding_agent_engine.py:571` — when `version_id is None`, compute
  `next_num = MAX(version_number)+1` and INSERT a stub row with the
  runtime/handler echoed into `definition` JSONB.
- **Zip-bomb defence.** The upload path accepts up to 50 MB compressed
  but a tiny zip can inflate to gigabytes. `upload_zip` checks
  `file_size / compress_size > 200` **before** calling `zf.read()` so
  we never decompress the bomb (`coding_agent_engine.py:416`). Aggregate
  uncompressed size is also capped at 100 MB and file count at
  `MAX_WORKSPACE_FILES = 200`. Zip-slip (`../` or absolute paths) is
  rejected in the same loop.
- **Lambda function-name squat.** Dept admins never pick the function
  name; the deployment service derives
  `a2tw-dept-tool-<tool_uuid>` deterministically
  (`tool_lambda_builder.py:73`). This closes one injection vector
  — an admin can't squat on another service's function name — and
  makes rollback idempotent.
- **Handler regex enforced in three places.** Phase 3 validates on
  commit (`coding_agent_engine.py:66`), Phase 4 re-validates on
  `start_build` (`tool_lambda_builder.py:66`), and the frontend form
  mirrors the same pattern (`DeptWorkstationPage.tsx:583`). Belt +
  braces: a DB-poisoned row can't inject shell payloads via the
  `LAMBDA_HANDLER` env var into the buildspec.
- **Approval lattice has three ladders.** `tools.tool_approvals` is the
  global-catalog ladder (Expert Agent-consumable tools).
  `governance.dept_tool_approval_requests` is the dept-admin → global
  admin ladder for Lambda-backed dept tools. `governance.department_tools.status`
  is the dept-visible lifecycle. All three mutate on the same
  submit/approve click in the UI, but they live in different routers
  (`tools.py`, `dept_tools.py`, `admin_approvals.py`). Touching one
  without the other is the usual cause of a tool stuck in `approved`
  but not `live`.
- **Approve requires a scan verdict.** `admin_approvals.py:100`
  explicitly allowlists `overall IN ('pass', 'warn')`. A missing
  `scan_result` or an unknown `overall` value returns 409, not 500 —
  this closes the bypass where `scan_result` is a dict without an
  `overall` key. If a legitimate tool gets stuck, fix the scanner, not
  the gate.
- **Partial unique index on in-flight deploys.** Retry after failure
  works because `succeeded|failed|cancelled` are excluded from
  `uq_tld_in_flight`. Two concurrent POSTs with the same
  `(tool_id, artifact_id)` while one is still `building` will collide
  at the DB, not silently clobber the Lambda.
