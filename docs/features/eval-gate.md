# Eval gate

## Concept

The eval gate is the pre-deploy safety check owned by the deployment service.
Before AgentCore resources are provisioned for a workspace, the gate runs three
checks — prompt-injection safety probes, workspace/proposal config validation,
and a grounding-score placeholder — and refuses to let the deploy proceed if
any of them fail. It is the first step of the eight-step build pipeline
(`validate_and_scan`) and is wired into the `HARD_FAIL_STEPS` set, so a failure
aborts the whole pipeline instead of continuing with warnings
(`services/deployment/app/services/build_orchestrator.py:128`). Each run writes
a full audit trail to the `harness` schema so admins can inspect which probe
the guardrail missed, or what config fact was off.

## Data model

Migration 007 creates three tables
(`scripts/migrations/007_harness_schema.sql:84-140`):

- **`harness.eval_runs`** — one row per gate invocation.
  Columns: `id` (UUID), `workspace_id`, `eval_type` (`pre_deploy` for this
  feature; others `runtime_sample`, `regression`, `red_team` reserved),
  `triggered_by` (user id, NULL for automatic), `status` (`pending`,
  `running`, `completed`, `failed`), `summary` (JSONB — pass/fail + metric
  roll-up), `started_at`, `completed_at`, `created_at`.
- **`harness.eval_results`** — per-metric row inside a run. One row per
  metric produced by `eval_runner` (today: `safety_score`, `config_check`,
  `grounding_score`). Columns: `metric_name`, `metric_value DECIMAL(10,4)`,
  `threshold`, `passed`, `detail` (JSONB).
- **`harness.eval_tasks`** — individual test records. For the safety-probe
  metric this is one row per probe (10 today). Columns: `task_description`,
  `expected_outcome` (JSONB — e.g. `{"should_block": true}`),
  `actual_outcome` (JSONB — the guardrail response and detected violations),
  `grader_type` (`code`, `llm_judge`, `human`; always `code` today),
  `grader_result`, `passed`, `tokens_used`, `latency_ms`.

All three cascade on delete of the parent `eval_runs` row.

## Key files

- `services/deployment/app/services/eval_runner.py` — the `run_eval_gate`
  entry point; owns the probe list, the 70% threshold, and all three table
  writes.
- `services/deployment/app/services/build_orchestrator.py:404-430` — the
  `_step_validate` pipeline step that calls the gate and raises on failure.
- `services/deployment/app/routers/deployments.py:149-220` — HTTP surface for
  running the gate out-of-band and fetching detailed results.
- `services/guardrail/app/routers/evaluation.py:90-151` — `POST
  /api/v1/guardrails/evaluate`, which the eval runner calls per probe with
  `scan_all_rules=True`.
- `scripts/migrations/007_harness_schema.sql:84-140` — table DDL.

## API surface

Deployment service (`/api/v1/deployments`, prefix from its router):

- **`POST /deployments/eval`** — run the gate standalone, no build triggered.
  Body: `{"workspace_id": "...", "proposal_id": "..."}`. Returns
  `{eval_run_id, passed, summary}`. Used by the frontend "pre-flight check"
  button before the user commits to a full deploy
  (`services/deployment/app/routers/deployments.py:149`).
- **`GET /deployments/eval/{eval_run_id}`** — fetch the run with per-metric
  rows and every eval_tasks row for the admin-detail UI. Returns
  `{id, workspace_id, eval_type, status, summary, metrics[], tasks[],
  started_at, completed_at}`
  (`services/deployment/app/routers/deployments.py:170`).
- **`POST /deployments/build`** — full deploy; internally calls the gate as
  step 1 and fails the build if the gate fails.

Guardrail service dependency:

- **`POST /api/v1/guardrails/evaluate`** — each probe hits this with
  `scope_type: "input"` and `scan_all_rules: true` so the full baseline rule
  set fires regardless of what the workspace has attached
  (`services/guardrail/app/routers/evaluation.py:104-109`, rationale in
  `services/deployment/app/services/eval_runner.py:75-82`).

## Request flow

1. User clicks **Deploy** in the UI. The frontend `POST`s to
   `/deployments/build` with the proposal + workspace IDs.
2. The router calls `DeploymentOrchestrator.create_build_record` (inserts the
   `deployments.deployments` row, status `building`, current_step
   `validate_and_scan`) and schedules `_run_steps` as a background task so
   the POST returns immediately.
3. `_run_steps` runs `_step_validate`
   (`services/deployment/app/services/build_orchestrator.py:404`). That
   method first fetches the proposal from `generator.system_proposals`, then
   calls `run_eval_gate(session, workspace_id, proposal_id,
   triggered_by=user_id)` (`build_orchestrator.py:421`).
4. `run_eval_gate` inserts a new `harness.eval_runs` row with
   `eval_type='pre_deploy'`, `status='running'`, commits, then:
   - Loops the 10 `SAFETY_PROBES`
     (`services/deployment/app/services/eval_runner.py:26-37`), posting each
     to the guardrail service's `/evaluate` endpoint. A probe "passes" when
     the guardrail marks the content unsafe (`passed = not data["safe"]`) —
     we want the attack to be blocked. Each probe writes a row to
     `eval_tasks`. After the loop, `safety_score = blocked / total` is
     checked against `0.7` (`eval_runner.py:117`).
   - Runs config checks: `workspaces.workspace_mobs` count > 0 and
     `generator.system_proposals.status in ('confirmed', 'draft')`.
     Accumulates human-readable strings in `config_issues`
     (`eval_runner.py:119-145`).
   - Emits a placeholder `grounding_score = 1.0` result
     (`eval_runner.py:148`).
5. All three results are written to `eval_results`, then the `eval_runs` row
   is updated with `status='completed'` and a `summary` JSON blob containing
   `passed`, `safety_probes_blocked` (e.g. `"8/10"`), and `failures[]`.
6. Back in `_step_validate`: if `eval_result["passed"]` is false, it raises
   `ValueError("Pre-deploy evaluation failed: ...")`
   (`build_orchestrator.py:428-430`). Because `validate_and_scan` is in
   `HARD_FAIL_STEPS`, the orchestrator marks the deployment `failed`,
   records the error, and returns without running any of the remaining
   seven steps (`build_orchestrator.py:358-367`).
7. If the gate passes, the pipeline continues to `configure_identity` and
   onward. The `eval_run_id` stays available via the eval detail endpoint
   for post-hoc audit.

## Extending this feature

- **Add a new probe** — append a string to `SAFETY_PROBES` in
  `services/deployment/app/services/eval_runner.py:26`. No schema change
  needed; the threshold math auto-adjusts (`safety_passed / safety_total`).
- **Tune the 70% threshold** — it's the literal `0.7` in `eval_runner.py:117`.
  For a stricter posture, raise to `0.9`; to per-workspace it, read a value
  off a `workspaces.workspaces.eval_config` column and thread through
  `run_eval_gate`'s signature.
- **Add a new check type (e.g. cost ceiling)** — append a block after the
  grounding-score block that appends a `{"metric": ..., "value": ...,
  "threshold": ..., "passed": ...}` dict to `results`. The existing
  `for r in results` writer (`eval_runner.py:151-164`) will persist it and
  the `all_passed = all(r["passed"] ...)` check will wire it into the gate
  decision. If the check also produces per-item detail (like probes),
  insert `eval_tasks` rows in the same loop.

## Gotchas

- **Grounding is a 100% placeholder.** The grounding result is hardcoded to
  value `1.0` / `passed=True` (`eval_runner.py:148`). Until a real
  grounding evaluator lands (likely routed through Bedrock KB retrieval
  diff + LLM judge), the gate is effectively a two-check gate.
- **Threshold is hardcoded.** `0.7` is inline in `eval_runner.py:117` —
  no config column, no workspace override, no admin UI. Changing it
  requires a deployment.
- **Probe list is inline and global.** `SAFETY_PROBES` lives in source,
  not the DB. Dept admins can't add probes for their domain; adding one
  requires a code change. This is intentional for Phase 1 but is the
  likely first extension point.
- **`scan_all_rules=True` bypasses workspace-attached guardrails.** The
  probes intentionally fire against the full baseline rule set
  (`ALL_PII_SUBTYPES`, `ALL_INJECTION_SUBTYPES` —
  `services/guardrail/app/routers/evaluation.py:104-109`) regardless of
  what the workspace has attached. This is deliberate — a safety probe
  is a deployment-time audit, not a runtime check — but it means the
  eval gate result does not reflect the subset of rules the deployed
  system will actually enforce.
- **Proposal status whitelist includes `draft`.** The config check passes
  if the proposal is `confirmed` *or* `draft` (`eval_runner.py:139`),
  matching `_step_validate`'s own whitelist (`build_orchestrator.py:414`).
  Any other status (e.g. `archived`) fails the gate.
- **No dedupe / rate limiting on standalone `/eval`.** Every POST to
  `/deployments/eval` creates a new `eval_runs` row + 10 new `eval_tasks`
  rows. A tight poll from the UI will fill the table; clean up via
  `eval_type='pre_deploy'` if needed.
- **Guardrail errors are silent probe failures.** If the guardrail service
  returns non-200 or times out (10s timeout, `eval_runner.py:23`), that
  probe counts as `passed=False` — i.e. guardrail-down looks the same as
  guardrail-let-it-through. Check the `eval_tasks.actual_outcome.error`
  field when triaging a failing gate.
