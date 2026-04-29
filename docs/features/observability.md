# Observability, Audit, and Cost

Three layers: CloudWatch metrics, Aurora audit rows, Aurora session budgets. Plus the in-app notification inbox and a not-yet-wired cost tracker.

## Concept

Observability in A2TW is three distinct layers, each with its own storage and its own failure mode:

- **Metrics** live in Amazon CloudWatch. Service-level invocation, latency, error, and session counts are published under `AWS/Bedrock-AgentCore` (for deployed agents) and `A2TW/<service>` (for the control-plane services). Nothing in Postgres.
- **Audit** lives in Aurora at `governance.audit_events`. Every mutating router action writes one row via `AuditLogger.log(...)` — append-only *by convention*, not by enforcement.
- **Budgets** live in Aurora at `harness.session_budgets`. Per-session token caps with pause/extend semantics. See [token-budget.md](token-budget.md) for the full flow.

Health scoring, notifications, and cost rollups are read-side composites built on top of these three sources. Two services touch this surface: `observability` owns the metrics/health/notification read paths and `audit_governance` owns the audit-query and cost paths. Writes are scattered — every control-plane service emits its own audit events, CloudWatch metrics are pushed from wherever the AWS SDK call originates, and `session_budgets` is updated only by the Expert Agent's `record_usage`.

## Data model

### `governance.audit_events` (append-only by convention)

DDL at `scripts/migrations/001_audit_events.sql:6-19`:

- `id UUID PK`, `actor_id UUID NOT NULL`, `actor_email`, `actor_role`
- `action VARCHAR(200) NOT NULL` — dotted verb, e.g. `agent.create`, `guardrail.bind_agent`
- `resource_type VARCHAR(100) NOT NULL`, `resource_id VARCHAR(256)`
- `department VARCHAR(200)`, `details JSONB NOT NULL DEFAULT '{}'`
- `ip_address`, `occurred_at`, `created_at`

Six indexes (`scripts/migrations/001_audit_events.sql:21-32`): `actor_id`, `action`, `(resource_type, resource_id)`, `department`, `occurred_at DESC`, and `(actor_id, occurred_at DESC)` for per-user recency queries.

**Append-only is architectural convention, not enforcement.** There is no RLS policy, no IAM DENY on DELETE, and no PostgreSQL trigger that blocks mutations. The guarantee is that no code path in the repo calls DELETE or UPDATE against this table — `AuditLogger._INSERT` (`packages/a2tw_common/a2tw_common/audit.py:22-28`) is the only statement hitting it.

### `harness.session_budgets`

Per-session token + cost caps. Not re-documented here — see [token-budget.md](token-budget.md) for columns, indexes, and the pause/extend flow. The `cost_budget_cents` / `cost_spent_cents` columns on this table are **reserved, not yet populated** by any write path. Likewise `max_tool_failures` / `tool_failures` are declared (for a circuit-breaker) but no code path increments `tool_failures` today.

### CloudWatch namespace

- Service metrics: `A2TW/<service>` — published via `AWSClientBase` wrapper (cite `docs/05-deployment-and-ops.md:131-132`).
- Agent runtime metrics: `AWS/Bedrock-AgentCore` — owned by Bedrock, read-only from our side (`services/observability/app/services/agentcore_metrics.py:34`).
- Dashboards: `a2tw-<env>-overview` provisioned by `monitoring-stack.ts` (cite `docs/05-deployment-and-ops.md:133`).

### What gets audited today (by-convention inventory)

Grep `AuditLogger` across `services/` returns ~50 call sites. They cluster as:

- **`core_domain`** — agent CRUD + harness updates, workspace CRUD + MOB/credential/KB bindings, mob CRUD + member/MCP bindings, data-source CRUD + MOB/workspace bindings, KB build events.
  Call sites: `services/core_domain/app/routers/agents.py`, `workspaces.py`, `mobs.py`, `data_sources.py`, `kb_build.py`.
- **`guardrail`** — `guardrail.create|update|delete|bind_agent` and every Cedar policy mutation.
  Call sites: `services/guardrail/app/routers/guardrails.py`, `cedar_policies.py`.
- **`deployment`** — tool Lambda build/deploy and tool playground invocations.
  Call sites: `services/deployment/app/routers/tool_lambda.py`, `tool_playground.py`.

- **`system_generator`** — `llm.invocation` once per Expert Agent turn, emitted after `record_usage` commits the token spend. `details` carries `model_id`, `input_tokens`, `output_tokens`, `workspace_id`, `session_id`, `latency_ms`, `had_guardrail_block`, `had_harness_block`.
  Call sites: `services/system_generator/app/services/expert_agent_engine.py` (`_emit_llm_invocation_audit` helper, invoked from `send_message` and `stream_message`).

Not audited today, though they arguably should be:

- Authentication events — no `auth.login` / `auth.logout` write path.
- Credential-read paths — reading a credential from Secrets Manager leaves no trace in `audit_events`.
- RBAC policy-deny outcomes — a denied action doesn't emit its own audit row.

Those are the obvious gaps to close when the audit layer graduates from by-convention to enforced.

## Key files

- `packages/a2tw_common/a2tw_common/audit.py:22-88` — `AuditLogger.log()`; fire-and-forget INSERT + commit, swallows all exceptions.
- `packages/a2tw_common/a2tw_common/audit.py:34-56` — `_REDACT_KEYS` list and `_redact()` walker, applied before INSERT.
- `services/observability/app/services/agentcore_metrics.py:45-109` — `AgentCoreMetricsCollector.collect()`; fans out to runtime + gateway metric fetchers.
- `services/observability/app/services/agentcore_metrics.py:232-293` — `_compute_health_score()`.
- `services/observability/app/routers/monitoring.py` — deployment metrics, logs, runtime-status, sessions endpoints.
- `services/observability/app/routers/notifications.py` — in-app notification inbox.
- `services/audit_governance/app/routers/audit.py` — `GET /audit/events` with role-scoped filtering.
- `services/audit_governance/app/services/cost_tracker.py` — mock in-memory cost summary; not wired to real usage data yet.
- `scripts/migrations/001_audit_events.sql` — `governance.audit_events` DDL.

## API surface

All routes are mounted behind the ALB's path-pattern routing (see `infra/cdk/config/services.ts`). Callers hit them through the user-portal proxy at `/api/v1/*`.

| Method | Path | Purpose | Auth |
|--------|------|---------|------|
| `GET` | `/monitoring/deployments` | List deployments the caller can view | Owner or admin (`monitoring.py:64-89`) |
| `GET` | `/monitoring/{deployment_id}/metrics` | Runtime + gateway metrics, composite `health_score` | Owner or admin (`monitoring.py:92-136`) |
| `GET` | `/monitoring/{deployment_id}/logs` | Tail CloudWatch log events | Owner or admin |
| `GET` | `/monitoring/{deployment_id}/runtime-status` | Live `GetAgentRuntime` status | Owner or admin |
| `GET` | `/monitoring/{deployment_id}/sessions` | Recent runtime sessions (one per log stream) | Owner or admin |
| `GET` | `/audit/events` | Role-scoped audit query | global admin = all; dept admin = own dept; user = own actions (`audit.py:23-28`) |
| `GET` | `/notifications` | In-app notification inbox | Current user |
| `PATCH` | `/notifications/{id}/read` | Mark as read | Current user |
| `GET` | `/notifications/unread-count` | Badge counter | Current user |

`/monitoring/*` is served by the `observability` service; `/audit/events` and the cost routes are served by `audit_governance`; `/notifications/*` is served by `observability`. The split mirrors the service boundary, not a conceptual one — expect cross-service queries (e.g. compliance scoring) to touch both.

## Request flow — one LLM call, four observability side-effects

A single Bedrock invocation during an Expert Agent turn triggers four independent writes:

1. **CloudWatch metric push** — `AWSClientBase` wraps the `bedrock-runtime:InvokeModel` call and emits latency + invocation count to `A2TW/<service>`. Failures here are swallowed by the boto client layer.
2. **Session budget UPDATE** — `record_usage()` increments `token_spent` and `steps_taken` on `harness.session_budgets` (see [token-budget.md](token-budget.md)). Swallows exceptions and returns a degraded default.
3. **Audit INSERT** — `expert_agent_engine._emit_llm_invocation_audit` calls `AuditLogger(session).log('llm.invocation', 'session', session_id, {...})` after `record_usage` returns. One row per turn lands in `governance.audit_events`. Fire-and-forget by default; set `A2TW_LLM_AUDIT_MANDATORY=true` to promote to strict mode and raise on insert failure (see Gotchas).
4. **Budget SSE frame** (streaming path only) — `stream_message` yields a `budget` event carrying the `record_usage` return payload so the client can render live spend.

None of the four is wrapped in a transaction with the others. A partial failure — CloudWatch throttle, audit INSERT rollback, session_budgets connection drop — leaves the sources briefly inconsistent. Session budget and audit each commit in their own transactions; CloudWatch is best-effort. Expect short windows where `session_budgets.token_spent` has moved but CloudWatch has not yet reflected the invocation, or where the budget update landed but the audit row didn't (in default fire-and-forget mode, this is observed as a WARNING in the system_generator service logs only).

## Health scoring

`_compute_health_score()` at `agentcore_metrics.py:232-293`. Formula:

```python
score = (
    latency_score * 0.25
    + error_score  * 0.30
    + availability * 0.25
    + 0.20            # throughput baseline — constant, NOT measured
)
```

Components (`agentcore_metrics.py:263-266`):

- `latency_score = max(0, min(1, 1 - (latency - 200) / 5000))` — linear from 200 ms (score 1.0) to 5200 ms (score 0.0).
- `error_score   = max(0, 1 - error_rate)` where `error_rate = (SystemErrors + UserErrors) / invocations`.
- `availability  = 1.0 if invocations > 0 else 0.0` — binary, not a real SLA.
- Throughput is a hardcoded `0.20` constant (`agentcore_metrics.py:272`); no measured component feeds it.

Status bands (`agentcore_metrics.py:275-280`): `score >= 0.9` → `healthy`; `>= 0.7` → `degraded`; else `critical`. When `collector_failed` (every CloudWatch call errored) or `not ever_invoked` (no data points yet), status is `unknown` and all components zero out (`agentcore_metrics.py:253-261`).

The collector tri-states its return shape on purpose: `collector_failed=True` means CloudWatch itself couldn't answer (IAM, throttle, network) and the UI should show a red banner; `ever_invoked=False` means the calls succeeded but the runtime has no data points yet and should render a blue "never invoked" banner; `ever_invoked=True` is the normal render path (`agentcore_metrics.py:78-95`). Don't collapse these three cases to a single "unhealthy" flag.

## Extending

- **Wire real throughput** — the constant `0.20` at `agentcore_metrics.py:272` should be replaced with a rate derived from `runtime_metrics["invocations"]` / `period_minutes`. The data is already collected; the scorer just ignores it.
- **Per-user quotas feeding dept/org rollups** — `cost_budget_cents` / `cost_spent_cents` on `session_budgets` are reserved but unused. A cost tracker that computes `(input_tokens * in_rate + output_tokens * out_rate)` per turn would populate them. The current `cost_tracker.py` returns a mock summary (`cost_tracker.py:5-16`).
- **Email + webhook alert routes** — `notification_store` (`services/observability/app/services/notification_store.py`) only supports in-app delivery. Add a dispatcher that fans out to SES / SNS / Slack webhooks keyed off the notification type.
- **Enforce mandatory audit events at the harness layer** — the Expert Agent's `llm.invocation` hook is the first call site with an opt-in strict mode (`A2TW_LLM_AUDIT_MANDATORY=true`). Everywhere else remains by-convention router calls. A middleware or SQLAlchemy event listener that auto-logs on auth failure, credential access, and policy-deny paths would close the silent-drop hole, and the mandatory-mode flag pattern generalises to other services that want fail-loud semantics.
- **Compliance scoring** — `services/audit_governance/app/services/compliance_calculator.py` exists but does not yet consume audit + metrics + eval-gate data to produce an `EXCELLENT / GOOD / NEEDS_IMPROVEMENT / HIGH_RISK` roll-up. That's the glue work.
- **Populate `ip_address` on audit rows.** The column exists on `audit_events` but `AuditLogger.log()` does not bind it. Thread the client IP through `get_current_user` (or a new `request: Request` parameter) and add it to the INSERT bindings at `audit.py:75-84`.
- **Back the notification store with a table.** Today the in-memory `notification_store` drops everything on a service restart. A minimal `governance.notifications` table keyed on `(user_id, created_at)` plus a `status` column would close the durability gap without requiring a full event bus.

## Gotchas

- **Append-only is convention, not enforcement.** No RLS, no IAM DENY, no PostgreSQL trigger blocks DELETE or UPDATE on `governance.audit_events`. The guarantee rests on the fact that no code path in the repo calls anything but `AuditLogger._INSERT` (`packages/a2tw_common/a2tw_common/audit.py:22-28`). A bad migration or an exploratory psql session could silently truncate the table.
- **Mandatory events have no enforcement.** `AuditLogger.log` is fire-and-forget — if the INSERT fails, it logs a warning and returns (`audit.py:87-88`). Router authors opt in by calling it; missed call sites fail silently, not loudly. Today ~50 call sites across `core_domain`, `guardrail`, `deployment`, and `system_generator` (grep `AuditLogger` for the full map). The Expert Agent's `llm.invocation` path is the only one that can be promoted to fail-loud via `A2TW_LLM_AUDIT_MANDATORY=true`; every other call site remains silent on insert failure.
- **`llm.invocation` audit is fire-and-forget by default.** `expert_agent_engine._emit_llm_invocation_audit` swallows insert failures and logs at WARNING — a dropped audit row never blocks the user-visible response. Set `A2TW_LLM_AUDIT_MANDATORY=true` in strict environments to fail the turn on audit-write failure. The flag is read once at module import, so a config change requires a service restart to take effect.
- **Health-score formula quirk.** Don't publish the formula as `0.25L + 0.30E + 0.20T + 0.25A`. The `0.20` is a constant baseline, not a measured throughput term (`agentcore_metrics.py:272`). A runtime with zero throughput still scores 0.20 on that axis.
- **Availability is binary.** `availability = 1.0 if invocations > 0 else 0.0` — this is an "ever invoked" flag, not a real SLA number. A runtime with one successful invocation in the last hour and 1000 failures still scores `availability = 1.0`.
- **No org entity.** The cost-attribution chain ends at department. There is no `identity.organizations` table; multi-department rollups are computed at query time, not stored.
- **Cost rollup is mocked.** `services/audit_governance/app/services/cost_tracker.py:5-16` returns a hardcoded summary (`total_cost_usd: 142.50`). The `/cost/*` routes wire through to this — do not trust them as real numbers until the real aggregator lands.
- **Redacted keys in audit details.** `AuditLogger._REDACT_KEYS` (`audit.py:34-39`) drops `lambda_env`, `source_config`, `vector_store_config`, `chunking_config`, `parsing_config`, `password`, `secret`, `token`, `api_key` before INSERT. Case-insensitive, applied recursively (`audit.py:42-56`). If a dept admin smuggles a secret under a non-matching key, it will be persisted.
- **Notification store is in-memory.** `services/observability/app/services/notification_store.py` holds notifications in `app.state.notifications` — a restart of the observability service drops the queue. No DB table backs it yet.
- **CloudWatch metrics are service-level, not user-level.** Bedrock per-invocation token counts (`InputTokenCount`, `OutputTokenCount`) live on the Bedrock namespace but are not yet aggregated into `A2TW/<service>` or attributed to a user / department. For per-user cost today, read `harness.session_budgets.token_spent`.
- **Earlier CloudWatch namespace bug.** Until 2026-04-24 the collector used `AWS/BedrockAgentCore/Runtime` with `AgentRuntimeName` — neither exists, so every metric silently returned zero. The fix is documented at `agentcore_metrics.py:16-21`; if you extend the collector, verify dimensions with `aws cloudwatch list-metrics --namespace AWS/Bedrock-AgentCore` before trusting any new series.
- **Audit role-scoping lives in the router, not the DB.** `services/audit_governance/app/routers/audit.py:23-28` rewrites `actor_id` or `department` based on `role_level` before hitting the query service. A bypass route that forgets this check would leak cross-department events. There is no row-level security as a second line of defence.
- **`ip_address` is nullable and rarely populated.** The column exists on `audit_events` (`001_audit_events.sql:16`) but `AuditLogger.log()` does not set it — none of the INSERT bindings include it (`audit.py:75-84`). For forensic IP trails, route the client IP through a new `AuditLogger.log` kwarg before relying on the column.
- **Notification store has no auth-owned delivery guarantee.** `notification_store.list_for_user` filters the in-memory dict by `user_id`, but there is no persistence, no retry, no at-least-once semantics. Treat the inbox as best-effort UX until backed by a table.
- **`AuditLogger` uses the caller's request-scoped AsyncSession.** Because `log()` calls `session.commit()` (`audit.py:86`), a router that passes in the request session commits all pending changes on that session when the audit row lands — not just the audit row. In practice routers commit their own work first, then audit; if you invert the order, you'll commit the audit event alongside unrelated mutations. Prefer the current pattern: business mutation → commit → audit.
- **`audit_events.occurred_at` defaults to `NOW()`, not a caller-supplied timestamp.** `AuditLogger.log()` does not bind the column (`audit.py:75-84`), so every row is timestamped at server-side commit. Replaying a queued batch or backfilling will stamp everything with the replay time — there is no `happened_at` / `logged_at` split.
