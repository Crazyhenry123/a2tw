# 04 — Request lifecycle

The single best way to learn how A2TW fits together is to trace one request end to end. This doc traces **a user sending a message to the Expert Agent** because that single request touches the most services (generator, guardrail, identity, credential, audit-governance) and exercises SSE streaming, guardrails, budgets, and proposal extraction.

Other lifecycles are briefly sketched at the end.

## The trace: "I want to build a sales-insights agent"

### 0. Setup state (already in place)

- User `alice.chen@example.com` (role `user`, dept `Engineering`) is logged in.
- A workspace named *sales-insights* exists for Alice.
- Alice has navigated to the **Assistants → Build** page.

### 1. Frontend: open a session

Page component calls `useExpertAgent()` (`frontend/packages/api-client/src/hooks/useExpertAgent.ts`) which issues:

```
POST /api/v1/sessions   {"workspace_id": "...", "intent": "..."}
```

**CloudFront → S3 (nothing)** — the POST is an XHR, not an asset. CloudFront forwards it to the ALB.

**ALB lookup** — path `/api/v1/sessions*` matches system-generator's path pattern (`infra/cdk/config/services.ts:74-82`, priority 40). Target group forwards to the system-generator task on port 8004.

### 2. system-generator: create session

Handler: `services/system_generator/app/routers/sessions.py` → `create_session()` → `app/services/expert_agent_engine.py::create_session`.

What happens:

1. **Auth**: `a2tw_common.auth.resolve_user_from_headers()` reads `X-Dev-User-Id` (dev) or the Cognito JWT (prod), loads the user's role and department from Redis (cache-aside), falls back to Aurora if cold.
2. **Ownership check**: confirms `alice.chen` owns the workspace.
3. **Row insert**: `INSERT INTO generator.generation_sessions (...) VALUES (...)` with status `active`.
4. **Budget init**: `app/services/budget_tracker.py::init_budget` inserts a row in `harness.session_budgets` with `token_budget=50000`.
5. Returns `{ session_id, status, proposal_id: null, ... }`.

The frontend gets the session_id and opens an EventSource to the stream endpoint.

### 3. Frontend: open SSE stream

```
POST /api/v1/sessions/{session_id}/stream   {"content": "build a sales-insights agent"}
```

Note: POST-based SSE, not GET. The browser `EventSource` API only supports GET, so A2TW uses `fetch()` with a `ReadableStream` reader in `api-client/src/hooks/useExpertAgent.ts`. Auth is the same header path as the POST above (no query-param fallback needed here because it's not the GET EventSource path — that fallback applies to catalog search).

### 4. system-generator: stream_message

Handler: `services/system_generator/app/routers/sessions.py:121-144`. It returns a `StreamingResponse` with media type `text/event-stream`. The generator body is `engine.stream_message(session, session_id, body.content, redis_client=redis)` from `app/services/expert_agent_engine.py`.

Inside `stream_message`:

1. **Load session** — `SELECT ... FROM generator.generation_sessions WHERE id = :id`.
2. **Input guardrail check** — `services/system_generator/app/services/guardrail_checker.py::check_guardrails` does an HTTP POST to `guardrail` service at `/api/v1/evaluations` with `scope="input"` and the user's raw content.
   - `guardrail` service runs **Layer 1** (local regex — PII, prompt-injection patterns) in `app/services/local_rule_engine.py`.
   - If layer 1 passes, **Layer 2** (Bedrock Guardrails API via `BedrockGuardrails` client from `a2tw_common.clients.aws`) runs.
   - Returns `{violated: bool, violations: [...]}`.
   - If blocked: engine yields `{"event": "guardrail_blocked", "data": "{\"scope\": \"input\", \"violations\": [...]}"}` and then `{"event": "done"}`. Zero LLM spend.
3. **Harness pre-check** — `harness_runtime.py` runs policy-gate validation (Cedar). On violation yields `harness_blocked` and terminates.
4. **Tool bindings load** — the Expert Agent is given `agent_tools.py` definitions: `scan_workspace_resources`, `list_available_agents`, `list_available_mobs`, `list_available_skills`, `estimate_system_cost`.
5. **Multi-level memory load** — `memory_manager.py` pulls relevant memories and injects them into the system prompt.
6. **Bedrock Converse call** — `bedrock_client.py` calls Bedrock with the Claude model ID, system prompt, tool definitions, message history.
   - Claude may call a tool. If it calls `scan_workspace_resources`, the engine issues an HTTP call to `credential` service at `/api/v1/resources` (with `X-Dev-User-Id` preserved) and returns the result to Claude.
7. **Streaming loop** — as Bedrock streams tokens back, the engine emits `{"event": "chunk", "data": "token"}`. Frontend concatenates into the chat bubble.
8. **Token counting** — `budget_tracker.record_usage(session_id, tokens_used)` atomically decrements `harness.session_budgets.token_spent`. Engine emits `{"event": "budget", "data": "{token_spent, token_budget, budget_remaining}"}`.
   - If budget exceeded: engine emits `{"event": "budget", ...status=budget_exceeded}` and terminates. User sees a pause-and-extend button.
9. **Output guardrail check** — same path as input but `scope="output"`. If blocked, the assistant text is replaced with a filtered message.
10. **Proposal extraction** — `proposal_builder.extract_proposal(assistant_text)` looks for an embedded structured proposal block. If found, `create_proposal()` inserts into `generator.system_proposals` and the engine yields `{"event": "proposal", "data": "{proposal_id}"}`.
11. **Session update** — messages array is JSON-patched into `generator.generation_sessions.messages`; status set to `proposal_ready` if a proposal was created.
12. **Memory extraction** — every 3rd turn, `memory_manager.extract_and_persist()` runs a small LLM call to distill memories into `generator.agent_memories`.
13. **Audit log** — `a2tw_common.audit.AuditLogger.log()` writes to `governance.audit_events`. This row is immutable and visible to the audit-governance service.
14. Engine yields `{"event": "done", "data": "{session_id, proposal_id}"}` and the generator returns.

### SSE events the browser actually sees

The full vocabulary from `expert_agent_engine.py`:

| Event | When | Data |
|-------|------|------|
| `chunk` | Each LLM token | JSON string (the token text) |
| `guardrail_blocked` | Input or output guardrail violation | `{scope, violations}` |
| `harness_blocked` | Policy-gate violation on input | `{scope, reason}` |
| `harness_warning` | Policy-gate warning on output | `{scope, warnings}` |
| `budget` | After token usage recorded | `{token_spent, token_budget, budget_remaining, status}` |
| `proposal` | Proposal extracted from assistant text | `{proposal_id}` |
| `error` | Any non-handled exception | Error string |
| `done` | End of stream | `{session_id, proposal_id}` |

### 5. Frontend: render

`useExpertAgent` dispatches into a reducer that drives the chat UI (`features/assistants/`) and the proposal-preview drawer (`features/proposals/`). On `proposal` event, it redirects to the Proposal Editor.

### 6. User confirms the proposal → deployment package build

This is a separate lifecycle — see [features/deployment-packages.md](features/deployment-packages.md) for the full trace. Short version:

1. User clicks **Confirm** → `POST /api/v1/proposals/{id}/confirm` to system-generator.
2. system-generator marks the proposal `confirmed`.
3. Frontend calls `POST /api/v1/packages` on deployment service. The `deployment` service runs `package_builder.py` → produces a zip of generated code from templates → writes `deployments.deployment_packages` row → signs manifest.
4. User clicks **Verify** → deployment service runs `package_verifier.py` in a Bedrock Code Interpreter sandbox → 6 probes → writes `deployments.package_verifications`. On failure, the repair-agent path runs asynchronously (system-generator's `package-repair-worker` consumes from Redis queue).
5. User clicks **Sign** (only enabled on verified package) → deployment service sets status `signed`.
6. User clicks **Deploy** → deployment service runs `build_orchestrator.py` through the 8-step AgentCore pipeline (see [features/agentcore-build-pipeline.md](features/agentcore-build-pipeline.md)).
7. SSE stream on `/api/v1/deployments/{id}/events` renders the step-by-step deploy progress.
8. On completion, the observability service begins polling AgentCore for metrics and logs.

## Other lifecycles in brief

### Catalog search (SSE live-search)

`GET /api/v1/mcp-servers/search/stream?q=slack&token=...` → credential service → Redis hot tier → thin results first → fan out to on-demand tier → each row streamed as SSE. Query-param auth because browser `EventSource` can't set headers.

### RBAC check

Any service → identity `/api/v1/internal/authorize` → Redis (permissions JSONB, 60 s TTL) → Aurora miss → response back. Failed auth returns 403 with a structured reason; service translates to user-facing error.

### Resource discovery

User clicks "Scan Resources" → credential `/api/v1/resources` → one of 13 scanners → boto3 with stored AWS creds → results → cache in Redis 5 min → return.

### Tool Studio (dept admin)

`POST /api/v1/tool-coder/sessions` → system-generator opens a coding-agent session → user edits code in Monaco → on save, `POST /api/v1/dept/tools` → core-domain stores `tool_code_artifacts` → `POST /api/v1/tool-deploy/{tool_id}` → deployment service kicks off CodeBuild → Lambda published → `tool_lambda_deployments` row created → dept gateway sync registers the tool target.

## Gotchas learned along the way

- **SSE keep-alive.** `X-Accel-Buffering: no` header is required because CloudFront default behavior buffers response bodies; without this your user sees one big blob at the end. See `sessions.py:137-141`.
- **POST-based SSE vs GET.** Expert Agent uses POST (the request body has the user message). Catalog search uses GET (query params for the search term, `?token=` for auth). Any other SSE endpoint should pick one deliberately, not accidentally.
- **Guardrail fail-open.** If the guardrail service is down, system-generator logs and proceeds (fail-open). This is a deliberate trade-off — Expert Agent availability wins over blocking every message. The harness later catches it. Documented in Phase 1 decisions.
- **Session budget is per-session, not per-user.** Each new Expert Agent session gets a fresh 50k-token budget. A user can start arbitrarily many sessions. Quota enforcement (monthly token quota) is a separate layer at the identity service.
- **Every exception must roll back.** See [03-data-model.md](03-data-model.md) Access patterns — `asyncpg` leaves the transaction poisoned otherwise and the next query 500s.

## Where to look next

- For a full trace of the deploy pipeline, see [features/agentcore-build-pipeline.md](features/agentcore-build-pipeline.md).
- For guardrail internals, see [features/guardrails.md](features/guardrails.md).
- For the budget pause/extend flow, see [features/token-budget.md](features/token-budget.md).
- For proposal → package → verify → sign → deploy, see [features/deployment-packages.md](features/deployment-packages.md).
