# Token budget

## Concept

Every Expert Agent session gets its own token budget (default 50,000 input+output tokens, set in `budget_tracker.py:12`). The budget is tracked per-session in `harness.session_budgets`, decremented on each turn, and flips the session status from `active` to `budget_exceeded` the moment `token_spent >= token_budget`. A paused session stays paused until an admin calls the extend endpoint, which adds tokens and resets status to `active`. This is deliberately distinct from the per-user monthly **quota** system (`identity.quota_templates` + `identity.user_quota_overrides`, enforced by the identity service at `/internal/quota/check` and `/quota/consume`) — quotas cap a user across all their sessions in a billing period; budget caps one session from runaway loops regardless of who owns it.

## Data model

Table `harness.session_budgets` (created in `scripts/migrations/007_harness_schema.sql:145`):

- `session_id UUID PRIMARY KEY`
- `agent_id UUID`, `workspace_id UUID`, `user_id UUID` — ownership
- `token_budget INT`, `token_spent INT DEFAULT 0` — primary dimension
- `cost_budget_cents INT`, `cost_spent_cents INT DEFAULT 0` — reserved for dollar budgets (unused today)
- `max_steps INT DEFAULT 50`, `steps_taken INT DEFAULT 0` — step-count cap
- `max_tool_failures INT DEFAULT 5`, `tool_failures INT DEFAULT 0` — consecutive-failure circuit breaker
- `status VARCHAR(20) DEFAULT 'active'` — `active` | `budget_exceeded` | `completed` | `killed`
- `paused_at TIMESTAMPTZ`, `resumed_at TIMESTAMPTZ` — set by `record_usage` / `extend_budget`
- `started_at`, `ended_at`

Indexed on `agent_id`, `workspace_id`, `status`.

## Key files

- `services/system_generator/app/services/budget_tracker.py` — `init_budget`, `record_usage`, `extend_budget`, `get_budget`. `DEFAULT_TOKEN_BUDGET = 50000` at `budget_tracker.py:12`.
- `services/system_generator/app/services/expert_agent_engine.py:240` — `init_budget` called during `create_session`. `expert_agent_engine.py:534` — `record_usage` + `budget` SSE event emission.
- `services/system_generator/app/routers/sessions.py:152` — `GET /sessions/{id}/budget`. `sessions.py:165` — `POST /sessions/{id}/budget/extend`.
- `scripts/migrations/007_harness_schema.sql:145` — `harness.session_budgets` DDL.
- `frontend/packages/user-portal/src/features/workspaces/WorkspaceDetailPage.tsx:527` — budget progress bar + Extend +10K button (the assistants feature itself delegates chat into the workspace detail page).

## API surface

- `GET /api/v1/sessions/{session_id}/budget` → `{token_budget, token_spent, budget_remaining, steps_taken, max_steps, status, budget_exceeded}`. Returns a default 50k shell if no row exists (`sessions.py:160`).
- `POST /api/v1/sessions/{session_id}/budget/extend` body `{additional_tokens?: int}` (defaults to 10000 at `sessions.py:173`) → same shape as get. Status flips back to `active`, `resumed_at = NOW()`.
- SSE `event: budget` emitted once per turn on the `/sessions/{id}/stream` endpoint. Payload is the JSON-serialized return of `record_usage`: `{token_budget, token_spent, tokens_this_turn, input_tokens, output_tokens, steps_taken, budget_exceeded, budget_remaining, status}`.

## Request flow

1. **Session init.** Frontend `POST /sessions` → `engine.create_session` → `init_budget(session, session_id, agent_id=session_id, workspace_id, user_id)` (`expert_agent_engine.py:240`). Row inserted with `token_budget=50000`, `status='active'`, `ON CONFLICT DO NOTHING`.
2. **Turn.** User sends a message. `stream_message` runs the Bedrock turn, collects `agent._last_usage` or falls back to a `len(text)//4` estimate (`expert_agent_engine.py:527-533`).
3. **Record.** `record_usage` runs a single `UPDATE ... SET token_spent = token_spent + :tokens, steps_taken = steps_taken + 1 RETURNING ...`. If the returned `token_spent >= token_budget` and status is still `active`, a second `UPDATE` flips status to `budget_exceeded` and stamps `paused_at = NOW()`.
4. **Emit.** The engine yields `{"event": "budget", "data": json.dumps(token_usage)}` (`expert_agent_engine.py:535`). The SSE wrapper in `sessions.py:139` passes it through as `event: budget\ndata: {...}`.
5. **Pause UX.** Frontend reads the event, updates the progress bar (`WorkspaceDetailPage.tsx:533`), turns the stroke red when `budget_exceeded`, and renders an **Extend +10K** button (`WorkspaceDetailPage.tsx:540`). No new turns are sent.
6. **Admin extend.** User clicks Extend → `POST /sessions/{id}/budget/extend` with `{additional_tokens: 10000}`. `extend_budget` runs `UPDATE ... SET token_budget = token_budget + :extra, status='active', resumed_at = NOW()`. Response refreshes the UI; the user can send messages again.

## Extending this feature

- **Change default.** Update `DEFAULT_TOKEN_BUDGET` in `budget_tracker.py:12` and the `50000` fallbacks in `sessions.py:161` and `WorkspaceDetailPage.tsx:531/534/537`.
- **Per-role default.** Pass an explicit `token_budget` into `init_budget` from `create_session`; look up the value from `identity.quota_templates` keyed on the user's role, or from a new `workspace_settings.default_session_budget` column.
- **Cost-based budget.** The schema already has `cost_budget_cents` and `cost_spent_cents`. Compute dollar cost per turn from `(input_tokens * in_rate + output_tokens * out_rate)` using the Bedrock model id, update both dimensions in `record_usage`, and flip `status='budget_exceeded'` when either dimension is crossed.
- **Tool-failure circuit breaker.** `max_tool_failures` / `tool_failures` columns are wired in the schema; extend `record_usage` (or a sibling helper called from the tool dispatcher) to increment `tool_failures` on exception and flip status when the cap is hit.

## Gotchas

- **Budget is per-session, not per-user.** A single user can open unlimited sessions and each gets a fresh 50k. Real abuse prevention lives in the identity service's monthly quota — budget is a session-level circuit breaker only.
- **Atomic decrement.** `record_usage` does the increment and the read in one `UPDATE ... RETURNING` to avoid a race under concurrent turns. Don't split it into SELECT-then-UPDATE; two streams on the same session could each read `token_spent < budget`, both proceed, and overshoot.
- **Status flip is a second statement.** The `RETURNING` comes from the increment; the `status='budget_exceeded'` update runs only if the first query shows we just crossed the threshold and the status was still `active`. If two turns cross the threshold simultaneously, both see `status='active'` in the returning row and both issue the status update — harmless but duplicated `paused_at`.
- **Pause UX depends on SSE event delivery.** If the `budget` event is dropped by the proxy, the frontend will not surface the Extend button. The `/sessions/{id}/budget` polling endpoint is the fallback; consider polling every 10s on long sessions.
- **All write paths swallow exceptions.** `init_budget`, `record_usage`, `extend_budget`, and `get_budget` all wrap their DB work in `try/except` and return a degraded-but-active default (see `budget_tracker.py:41,98,127,160`). A broken Postgres connection will silently disable budgets rather than fail the chat turn — monitor `"Failed to ... (non-fatal)"` log lines.
- **Status `completed` / `killed` are declared in the schema but never written.** Only `active` and `budget_exceeded` are set by the current code paths; treat the other two as reserved for future lifecycle work.
- **`max_steps` default mismatch.** Schema defaults `max_steps=50` (migration line 156) but `init_budget` writes `DEFAULT_MAX_STEPS=100` (`budget_tracker.py:13`) on insert. New rows get 100; any direct inserts bypassing `init_budget` get 50.
