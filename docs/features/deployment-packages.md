# Deployment packages

## Concept

A deployment package is a versioned, reviewable S3 artifact built from a
confirmed `ProposalV2` and exposed at `/api/v1/packages/*`. Introduced in
migration 016, it replaces the earlier "proposal is directly deployable"
model: the proposal captures intent, the package captures *executable
code + configs + policies* with a deterministic content hash that can be
reviewed file-by-file, edited, sandboxed, signed, and then deployed as the
exact artifact that was approved. Every build writes a row in
`deployments.deployment_packages`; signing freezes the manifest; the
8-step build orchestrator at `services/deployment/app/services/build_orchestrator.py:330`
deploys the *signed* zip (not a repack of the proposal — see
`01843a2`).

## Data model

### `deployments.deployment_packages` (migrations 016, 017, 023, 024)

Source: `scripts/migrations/016_deployment_packages.sql:13`.

| column | type | notes |
| --- | --- | --- |
| `pkg_id` | `UUID PK` | opaque — review URLs key off this |
| `workspace_id` | `UUID NOT NULL` | FK `workspaces.workspaces(id)` (017) |
| `proposal_id` | `UUID NOT NULL` | FK `generator.system_proposals(id)`; `UNIQUE` (024) |
| `s3_prefix` | `VARCHAR(128)` | `packages/{pkg_id}/` — shrunk from 512 in 017 |
| `content_hash` | `VARCHAR(128)` | sha256 over sorted file checksums |
| `manifest` | `JSONB` | capped at 1 MiB by `chk_packages_manifest_size` |
| `status` | `VARCHAR(32)` | `built` \| `build_failed` (023) \| `signed` \| `deployed` \| `deprecated` |
| `built_at` | `TIMESTAMPTZ` | defaults `NOW()` |
| `signed_at`, `signed_by` | `TIMESTAMPTZ`, `UUID` | null until sign endpoint runs |
| `deployment_id` | `UUID` | FK `deployments.deployments(id) ON DELETE SET NULL` |

Indexes: `idx_packages_workspace_built_desc(workspace_id, built_at DESC)`
covers the list query; `idx_packages_deployment_id` is a partial index
(WHERE NOT NULL) for reverse lookup.

### `deployments.package_verifications` (migration 026)

Source: `scripts/migrations/026_package_verifications.sql:13`.

| column | type | notes |
| --- | --- | --- |
| `id` | `UUID PK DEFAULT gen_random_uuid()` | |
| `pkg_id` | `UUID NOT NULL` | FK `deployment_packages(pkg_id) ON DELETE CASCADE` |
| `content_hash` | `VARCHAR(128) NOT NULL` | hash probes were run against |
| `passed` | `BOOLEAN NOT NULL` | |
| `probes` | `JSONB` | list of per-probe `{name, passed, exit_code, stdout, stderr, duration_ms}` |
| `duration_ms` | `INTEGER` | |
| `error` | `TEXT` | populated if the verifier itself crashed |
| `verified_at`, `verified_by` | `TIMESTAMPTZ`, `UUID` | |

Partial index `idx_pkgver_hash(pkg_id, content_hash) WHERE passed=TRUE`
makes the sign-gate lookup ("any passing run for *this* hash") O(log n).

### `deployments.repair_jobs` (`add_repair_jobs_table.sql`)

Source: `scripts/migrations/add_repair_jobs_table.sql:12`.

| column | notes |
| --- | --- |
| `id` `UUID PK` | surfaces as `repair_job_id` on the API |
| `package_id`, `proposal_id`, `workspace_id`, `user_id` | all `UUID NOT NULL` |
| `status` | `queued` \| `running` \| `succeeded` \| `failed` \| `cancelled` |
| `progress` `JSONB` | live-updated by the worker's `on_progress` callback |
| `outcome` `JSONB` | `RepairOutcome.to_dict()` when finished |
| `created_at`, `started_at`, `finished_at` | timestamps |

Partial index `idx_repair_jobs_status_created(status, created_at) WHERE
status IN ('queued','running')` is what the worker (and future reaper)
uses to find live jobs.

### `governance.package_escalations` (migration 027)

Source: `scripts/migrations/027_package_escalations.sql:16`.

Enum `governance.escalation_status`: `open` | `acknowledged` | `resolved`
| `dismissed`. Columns: `pkg_id`, `proposal_id`, `workspace_id`,
`department`, `opened_by`, `opened_by_agent BOOLEAN`, `reason`, `summary`,
`residual_findings JSONB`, `suggested_action`, `status`, `resolved_at`,
`resolved_by`, `resolution_note`, `created_at`, `updated_at`.

Key indexes:
- `idx_pkg_esc_open(department, created_at) WHERE status='open'` — dept-admin inbox.
- `uq_pkg_esc_open_one_per_pkg_reason(pkg_id, reason) WHERE status='open'` —
  prevents the repair agent from filing duplicate escalations if a rebuild
  loops around the same block.

## Key files

- `services/deployment/app/routers/packages.py` — all endpoints except deploy + escalation-resolve.
- `services/deployment/app/services/package_builder.py` — orchestrates resolve → render → zip → S3 → row.
- `services/deployment/app/services/agent_packager.py` — per-agent code+config materialization.
- `services/deployment/app/services/code_validator.py` — static AST checks attached to the manifest.
- `services/deployment/app/services/package_verifier.py` — sandboxed runtime probes.
- `services/deployment/app/services/framework_adapters.py:52` (`AgentFrameworkAdapter`), `:85` (`StrandsAdapter`), `:495` (`get_adapter`).
- `services/deployment/app/services/template_engine.py`, `render_context.py`, `skill_resolver.py`.
- `services/deployment/app/templates/strands/` — Jinja templates for the sole supported adapter today.
- `services/deployment/app/services/build_orchestrator.py:558` — `_step_package` pulls the signed zip.
- `services/system_generator/app/services/expert_engine/worker.py` — Redis `BRPOP` loop that drives repair jobs.
- `services/system_generator/app/services/expert_engine/personas/package_repair.py` — the repair persona and iteration-cap logic.
- `services/audit_governance/app/routers/package_escalations.py` — inbox + resolve endpoints.
- `frontend/packages/user-portal/src/features/packages/` — `PackageReviewPage.tsx`, `FileTree.tsx`, `PackageRepairCard.tsx`, `PackageEscalationsCard.tsx`, `PackagesListPage.tsx`.

## API surface

All under `/api/v1`.

| method + path | handler | purpose |
| --- | --- | --- |
| `POST /packages/build` | `packages.py:185` | Build/upsert a package from a confirmed proposal. Returns `{pkg_id, s3_prefix, manifest}`. 201. |
| `GET /packages?workspace_id=` | `packages.py:311` | List packages for a workspace. |
| `GET /packages/{pkg_id}` | `packages.py:329` | Manifest + signed S3 URLs per file. |
| `GET /packages/{pkg_id}/files/{path}` | `packages.py:353` | Auth-gated S3 proxy. |
| `PUT /packages/{pkg_id}/files/{path}` | `packages.py:389` | Overwrite file, recompute checksum, auto-revert `signed → built`. |
| `POST /packages/{pkg_id}/validate` | `packages.py:575` | Static AST/JSON/Cedar sweep over current S3 bytes. |
| `POST /packages/{pkg_id}/verify` | `packages.py:660` | Run the 6-probe sandbox. Inserts into `package_verifications`. |
| `GET /packages/{pkg_id}/verify` | `packages.py:732` | Latest run + `stale` flag if hash drifted. |
| `POST /packages/{pkg_id}/sign` | `packages.py:469` | Freeze. Gated on `status != build_failed` *and* a passing verification for the current `content_hash`. |
| `POST /packages/{pkg_id}/repair` | `packages.py:789` | Create `repair_jobs` row + `LPUSH` to `a2tw:repair_jobs:queue`. 202. |
| `GET /packages/{pkg_id}/repair/{repair_job_id}` | `packages.py:879` | Progress + outcome polling. |
| `POST /deployments/build` | `deployments.py:22` | Gate: package must exist and be `signed`. Runs the 8-step pipeline. |
| `POST /package-escalations` | `package_escalations.py:94` | Repair agent opens an escalation (or UI "Escalate" button). |
| `GET /package-escalations/mine` | `package_escalations.py:155` | User-facing list of escalations on their packages. |
| `GET /package-escalations` | `package_escalations.py:182` | Dept-admin inbox (role_level ≤ 1). |
| `PATCH /package-escalations/{id}/resolve` | `package_escalations.py:216` | Admin decision — `resolved` or `dismissed`. |

The `/proposals/{id}/scan` route (on generator, not here) returns
`{proposal_id, has_critical, findings[]}` — the frontend must unwrap
`.findings` rather than treat the response as a bare array.

## Request flow

### 1. Confirm → build

The user confirms a proposal in the user portal; the packages tab calls
`POST /packages/build` with `{proposal_id}`. `packages.py:185`:

1. `_load_proposal` fetches the row; rejects any status that isn't
   `confirmed` or `draft` (`packages.py:120`).
2. `_ensure_workspace_access` (`:59`) enforces level-0/1/2 RBAC.
3. Look for an existing row keyed on `proposal_id`. Because migration 024
   added `UNIQUE(proposal_id)`, there's at most one. If `status='deployed'`,
   refuse with 409 ("create a new proposal revision").
4. `PackageBuilder.build(proposal, strict=False)` runs:
   - `skill_resolver.py` resolves every slug → `ResolvedSkill` (emitting
     `skill_authorization_errors` entries when a dept hasn't approved it).
   - `render_context.py` assembles the per-agent context.
   - `framework_adapters.get_adapter("strands")` returns `StrandsAdapter`
     (`framework_adapters.py:85`), which uses `template_engine.py` against
     `services/deployment/app/templates/strands/`.
   - `agent_packager.py` produces per-agent source.
   - `code_validator.py` walks the emitted Python (`validation_errors`
     attach to the manifest).
   - Cedar policies compile into `policy.cedar`.
   - **`requirements.txt`** is bundled so AgentCore installs deps on cold
     start (commit `0d6e58a`).
   - Everything zips, uploads under `s3://{packages_bucket}/packages/{pkg_id}/`.
5. If the manifest has `skill_authorization_errors` or `validation_errors`,
   the row status is `build_failed` (migration 023); otherwise `built`.
   The UPSERT keeps the same `pkg_id` across rebuilds so review URLs stay
   stable (`packages.py:243`) and always clears `signed_at` / `signed_by`.

### 2. Verify (6-probe sandbox)

User clicks **Verify** → `POST /packages/{pkg_id}/verify` →
`PackageVerifier.verify()` (`package_verifier.py:212`):

1. `start_code_interpreter_session` on `aws.codeinterpreter.v1` with
   `sessionTimeoutSeconds=300` (`:294`).
2. `_upload_files` batches text files (`_WRITE_BATCH=40`) via `writeFiles`,
   **prepending `stubs/sitecustomize.py` with the `_STUB_PREAMBLE`**
   (`package_verifier.py:79`) so `strands`, `strands.models`,
   `bedrock_agentcore.runtime`, `a2tw_runtime`, `a2tw_runtime.observability`,
   `a2tw_runtime.skills`, `a2tw_runtime.gateway` register in `sys.modules`
   before the generated code imports.
3. `_build_probes` (`:326`) emits the **6 probes** for a standard 4-agent
   package:
   1. `py_compile` — `python -m py_compile` over every `.py` at once (syntax).
   2. `import_entry_point` — imports `src.entry_point`, asserts a
      top-level `handle` or `invoke` callable (`:360`).
   3–6. `import_{agent_name}` — one probe per `src/agents/{name}.py`.
       The count scales with `agent_files`; a single-agent package is
       3 probes, a 4-agent package is 6.
4. Each probe runs via `executeCommand`; `exitCode==0` means pass
   (`:393`). `stdout`/`stderr` are trimmed to last 2 KB for storage.
5. `finally:` always calls `stop_code_interpreter_session` to avoid
   leaking the quota-consuming sandbox (`:260`).
6. Router inserts into `deployments.package_verifications` keyed to the
   current `content_hash` (`packages.py:711`).

### 3. Failure path — repair loop

If the verifier `passed=False` (or the build left findings on the
manifest), the UI's `PackageRepairCard` shows "Ask the expert to fix".
`POST /packages/{pkg_id}/repair` (`packages.py:789`):

1. Refuses if no findings exist — including a check for "latest
   verification failed against current hash" so sandbox-only failures
   still enqueue (`packages.py:818`).
2. Refuses if another `queued|running` job for this `package_id` exists
   (`packages.py:840`).
3. Inserts a `deployments.repair_jobs` row (`status='queued'`).
4. `redis.lpush("a2tw:repair_jobs:queue", repair_job_id)` —
   `_REPAIR_QUEUE_KEY` matches the worker side (`packages.py:786`,
   `worker.py:39`).

The `package-repair-worker` in system_generator (`worker.py:45`):

1. `BRPOP a2tw:repair_jobs:queue 5` in a loop, preempted by the
   FastAPI lifespan `stop_event`.
2. `_process_one_job` flips the row to `running`, opens a dedicated
   `persona_session`, calls `package_repair.run(...)`.
3. `package_repair.run` (`personas/package_repair.py`) iterates:
   - `_current_findings` snapshots resolver + validator + verifier
     findings.
   - **Iteration cap**: 3 by default (`MAX_REPAIR_ITERATIONS`), **5 for
     verifier-driven runs** (`MAX_REPAIR_ITERATIONS_VERIFY`) because
     each verify cycle is a 4-step dance (read → patch → rebuild →
     re-verify) vs build-findings' 3-step (`package_repair.py:37-43, 377`).
   - The persona runs Sonnet 4.6 primary; on plateau (no reduction in
     `_total_findings_count` across `PLATEAU_THRESHOLD=2` iterations) it
     swaps in Opus 4.7 as adjudicator.
   - Each cycle MUST call `repair_rebuild_package` after a patch and
     `repair_verify_package` (for verifier-triggered runs) before the
     next findings read — invariant 2 of the system prompt
     (`package_repair.py:66`).
4. Unfixable reasons (`not_approved`, `not_live_in_dept`,
   `incomplete_definition`, `dept_unknown`) skip the loop and route to
   `_auto_escalate_unfixable` → POST `/package-escalations`
   (`tools/package_write.py:802`) → row in `governance.package_escalations`.
5. Post-rebuild, if all findings clear, the row flips back to `built`;
   the user's UI clears the card and Verify is re-enabled.
6. Worker writes final `status` + `outcome` back to the `repair_jobs` row.

### 4. Sign

`POST /packages/{pkg_id}/sign` (`packages.py:469`):

1. 409 if `status='build_failed'` — findings must be cleared first.
2. 409 if no row in `package_verifications` with
   `content_hash == packages.content_hash AND passed=TRUE` — the Phase
   5.4 verification gate (`packages.py:499`). *Any* file edit
   invalidates prior verification the same way it invalidates the
   signature, because `PUT /files/...` recomputes the checksum.
3. Recomputes `content_hash` over sorted manifest file checksums
   (excluding `manifest.json`).
4. Optimistic-locked UPDATE `WHERE pkg_id=:pkg AND status<>'signed'`;
   `rowcount==0` → 409.
5. Re-uploads `manifest.json` to S3 so disk and DB stay in sync.

### 5. Deploy

`POST /deployments/build` (`deployments.py:22`):

1. Lookup `deployment_packages WHERE proposal_id=:pr`.
2. If missing → "Build the package first". If `deployed` → "already
   deployed". If `build_failed` → "resolve findings". If not `signed` →
   "Sign first". (`deployments.py:40-66`)
3. `DeploymentOrchestrator.create_build_record` inserts the `deployments`
   row and first event synchronously.
4. Background task runs the 8-step pipeline; step 6 `_step_package`
   (`build_orchestrator.py:558`) downloads every file under
   `packages/{pkg_id}/` from S3, adds `a2tw_runtime/` source at the zip
   root, and hands the bundle to AgentCore. This is what "deploy the
   signed package, not a repack of the proposal" (commit `01843a2`) means
   in code.
5. `HARD_FAIL_STEPS = {"validate_and_scan", "package", "deploy"}`
   (`build_orchestrator.py:128`) — commit `2735758` made these fatal
   instead of warn-and-continue. `package` and `deploy` are load-bearing
   because nothing downstream runs if the zip didn't upload or the
   runtime didn't register.

## Extending this feature

### Add a new verifier probe

1. Extend `_build_probes` in `package_verifier.py:326`. Each probe is a
   `Probe(name, command, expect_exit=0)` — `cd pkg && PYTHONPATH=../stubs
   python -c '...'` is the usual shape. Keep output small: `stdout`/`stderr`
   are trimmed to 2 KB before persistence.
2. Persisted probe JSON shape is defined in
   `VerificationResult.to_dict()` (`package_verifier.py:175`); the
   frontend reads the array as-is.
3. If the probe needs a new stubbed module, extend `_STUB_PREAMBLE`
   (`:79`) and add factory entries at the bottom of that string. Keep
   stubs structurally complete but runtime-inert — verify answers "does
   the code have the right shape", not "does it run".

### Change the repair iteration cap

Two constants in
`services/system_generator/app/services/expert_engine/personas/package_repair.py`:

- `MAX_REPAIR_ITERATIONS = 3` (`:37`) — for build-time findings.
- `MAX_REPAIR_ITERATIONS_VERIFY = 5` (`:43`) — for verifier-driven runs.

The selector at `:377` picks the verify variant whenever `len(verifier) > 0`
at run start. `PLATEAU_THRESHOLD` (`:50`) controls how many flat
iterations trigger the adjudicator swap. Bumping the cap without
raising `tracker`-tracked budget will just blow more Sonnet tokens per
stuck run; re-tune both together.

### Add a new package status

1. Update the CHECK in `023_package_build_failed_status.sql` (or author a
   new migration 028+ following the same `DROP CONSTRAINT IF EXISTS` +
   `ADD CONSTRAINT` idempotent pattern).
2. Set `row_status` in `build_package` (`packages.py:241`) or teach the
   relevant endpoint to write it.
3. Teach the sign-gate (`packages.py:480-492`), the deploy-gate
   (`deployments.py:45-66`), and the repair-refusal (`packages.py:807`)
   how to treat the new status.
4. Update the frontend `PackageReviewPage.tsx` status pill + CTA matrix.

### Add a new framework adapter

1. Subclass `AgentFrameworkAdapter` (`framework_adapters.py:52`) — see
   `StrandsAdapter` at `:85` for the contract (render entry point,
   render per-agent module, declare `requirements`).
2. Register in `get_adapter()` dispatcher (`:495`).
3. Drop a templates directory at
   `services/deployment/app/templates/{framework}/` mirroring the
   `strands/` layout.
4. If the adapter's generated code needs new runtime libs stubbed during
   verify, extend `_STUB_PREAMBLE`. The `_TEXT_EXTS` allowlist
   (`package_verifier.py:51`) may also need new suffixes.

## Gotchas

- **Verifier stub preamble.** The CI sandbox runs a minimal Python image
  — `strands`, `bedrock_agentcore`, `a2tw_runtime` aren't installed. We
  write `stubs/sitecustomize.py` with `_STUB_PREAMBLE`
  (`package_verifier.py:79`) and set `PYTHONPATH=../stubs` so shim
  modules register before generated code imports. Verify is a
  code-shape check, *not* a library-availability check, and this keeps
  it working on air-gapped Isengard accounts.

- **Deploy the signed package, not a repack of the proposal** (commit
  `01843a2`). Pre-Phase-7 the orchestrator regenerated code from the
  proposal at deploy time, so the bytes deployed weren't necessarily the
  bytes signed. `_step_package` (`build_orchestrator.py:558`) now loads
  the `deployment_packages` row keyed on `proposal_id`, fetches every
  file under `packages/{pkg_id}/`, and hands *that* to AgentCore.

- **`requirements.txt` must be in the zip.** Commit `0d6e58a` added the
  file to the package build so AgentCore installs deps before cold start.
  Previously cold-starts failed with `ModuleNotFoundError` on
  non-stdlib imports.

- **Proposal scan envelope.** `/proposals/{id}/scan` returns
  `{proposal_id, has_critical, findings[]}`. The frontend card renderer
  must unwrap `.findings`; treating the response as a bare array yields
  "0 findings" forever while the counter UI lies about a clean scan.

- **Migration 024: one package per proposal.** `UNIQUE(proposal_id)` on
  `deployment_packages`. Every rebuild UPSERTs the same row, keeps the
  same `pkg_id`, and always clears `signed_at`/`signed_by`
  (`packages.py:243`). Users asking "where are my old packages?" after
  this migration will only see the latest — intentional; create a new
  proposal revision for a new package.

- **Repair worker Redis key.** `a2tw:repair_jobs:queue` — both
  `packages.py:786` (producer) and `worker.py:39` (consumer) hardcode
  this. Rename in one place and the queue silently stops draining;
  change it in both together or extract to a shared constant.

- **Sign is gated on verification, not just build.** Even a
  `status='built'` package can't sign without a passing
  `package_verifications` row for the *current* `content_hash`
  (`packages.py:499`). Any `PUT /files/...` recomputes that hash and
  forces re-verify before re-sign; the latest-verify API exposes a
  `stale` boolean so the UI can distinguish "never verified" from
  "verified but drifted".

- **Commit `2735758` dropped the `s3_prefix` column guard** in the
  build orchestrator and made `validate_and_scan`, `package`, and
  `deploy` hard-fail steps. If any of the three raises, the deployment
  row ends up in `failed` rather than "deployed-but-broken" — don't
  re-soften these without re-reading the commit message.
