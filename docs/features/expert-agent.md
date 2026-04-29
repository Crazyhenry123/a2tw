# Expert Agent

## Concept

The Expert Agent is the LLM-driven system architect at the heart of A2TW.
The user opens the Studio chat surface, describes what they want to build,
and the Expert Agent — Claude on Bedrock driven through the Strands Agents
SDK — holds a multi-turn conversation, calls platform-inspection tools
(`scan_workspace_resources`, `list_available_*`, `get_skill_detail`,
`estimate_system_cost`), accumulates design context, and eventually emits
a fenced ```proposal``` block containing a full ProposalV2 payload. That
payload is extracted, scanned for critical misalignments against the live
workspace, and — once confirmed — becomes the input to the deployment
package builder. The service streams every assistant token back to the
browser over SSE along with structured side-channel events
(`proposal`, `guardrail_blocked`, `harness_blocked`, `harness_warning`,
`budget`, `error`, `done`) so the UI can render a live chat, a sidebar of
workspace resources, and an inline proposal preview without polling.

## Data model

All five tables back a single Expert Agent session. Four live in schema
`generator`; one lives in schema `harness` because budget tracking is
cross-cutting with runtime.

- `generator.expert_agent_configs` — 1:1 with a workspace. Per-workspace
  overrides for `model_id`, `system_prompt`, `temperature`, `max_tokens`.
  Loaded on every turn by `_load_expert_config`
  (`services/system_generator/app/services/expert_agent_engine.py:141`);
  falls back to `settings.default_model_id` + 0.7 / 4096.
  Defined in `dataModel/postgresql-schema/06-generator.sql:52`.
- `generator.generation_sessions` — one row per chat. Columns: `id`,
  `workspace_id`, `user_id`, `status` (ENUM: `active|completed|abandoned`),
  `messages` (JSONB array of `{role, content, timestamp}`),
  `proposal_id` (FK to `system_proposals`, nullable), `created_at`.
  Defined at `dataModel/postgresql-schema/06-generator.sql:128`. The
  whole conversation lives in the JSONB column; every turn rewrites it
  in a single UPDATE, e.g. `expert_agent_engine.py:413`.
- `generator.system_proposals` — versioned ProposalV2 artifact. Canonical
  v2 body lives in the `architecture` JSONB column; `orchestration_plan`
  and `resource_estimate` are back-compat projections.
  `system_type` is the narrow ENUM (`multi_agent|workflow|hybrid`);
  free-form system_type strings live inside `architecture.system_type`.
  `status` ENUM: `draft|confirmed|building|deployed|failed`.
  Defined at `dataModel/postgresql-schema/06-generator.sql:80`.
  Self-FK via `parent_version_id` gives iteration lineage.
- `generator.agent_memories` — persistent memory store. Row per extracted
  memory with `user_id`, `workspace_id` (NULL = global/cross-workspace),
  `category` (enforced CHECK: `session_summary`, `design_decision`,
  `preference`, `fact`, `pattern`, `resource_note`, `iteration_note`),
  `content`, `relevance_score`, `token_count`, `source_session_id`,
  `expires_at`. Defined at `scripts/init-schemas.sql:1759`. Note the
  intentional absence of an `updated_at` trigger — `last_accessed_at`
  is the mutation timestamp; see migration 018 for the fix.
- `generator.memory_quotas` — admin-set per-department byte ceilings
  for global and workspace-scoped memory
  (`scripts/init-schemas.sql:1793`).
- `harness.session_budgets` — PK `session_id`. `token_budget`,
  `token_spent`, `cost_budget_cents`, `cost_spent_cents`, `max_steps`,
  `steps_taken`, `max_tool_failures`, `tool_failures`, `status`
  (`active|budget_exceeded|completed|killed`), `paused_at`, `resumed_at`.
  Defined at `scripts/migrations/007_harness_schema.sql:145`. The Expert
  Agent inserts the row on session create and updates it per turn in
  `budget_tracker.py`.

## Key files

Engine core:

- `services/system_generator/app/main.py` — FastAPI app factory, lifespan
  startup (Postgres engine, Redis client, package-repair worker task on
  `asyncio.create_task`), router registration for `health`, `sessions`,
  `proposals`, `memory`, `tool_coder`.
- `services/system_generator/app/services/expert_agent_engine.py` —
  the engine. `create_session`, `send_message`, `stream_message`,
  `list_sessions`, `get_session`. `_build_agent` at :115 wires the
  Strands `Agent` with a `SlidingWindowConversationManager(window_size=20)`
  and `callback_handler=None` (the engine drives streaming directly).
- `services/system_generator/app/services/expert_engine/` — Phase-5
  supporting modules. `personas/proposal_author.py` is a thin re-export
  over the legacy engine (byte-identical regression shim);
  `personas/package_repair.py` + `worker.py` + `tools/package_write.py`
  + `tools/strands_bindings.py` power the separate package-repair persona.
  `cost_tracker.py` + `pricing.py` aggregate token usage to USD.
- `services/system_generator/app/services/prompt_assembler.py` — builds
  the Expert Agent system prompt from workspace context + memories +
  optional per-workspace custom prompt. Context is serialized as JSON
  inside a fenced block (:26).

Routers:

- `services/system_generator/app/routers/sessions.py` — the streaming and
  sync chat API. `POST /api/v1/sessions` (`:82`),
  `POST /api/v1/sessions/{id}/stream` (`:121`) returns a
  `StreamingResponse` with `media_type="text/event-stream"` and the
  `X-Accel-Buffering: no` header required to disable nginx/ALB buffering.
  Budget and checkpoint endpoints live here too.
- `services/system_generator/app/routers/proposals.py` —
  `GET/PUT /proposals/{id}`, `POST /proposals/{id}/scan`,
  `POST /proposals/{id}/confirm`. The scan endpoint returns a
  structured envelope `{proposal_id, has_critical, findings[]}`
  (`:245`) — the frontend must unwrap `.findings`.
- `services/system_generator/app/routers/memory.py` — `/memory` CRUD and
  admin quota management.

Tools:

- `services/system_generator/app/services/agent_tools.py` — Strands-
  decorated tool functions. Two families: HTTP tools that call sibling
  services (`scan_workspace_resources`, `list_available_agents`, etc.)
  and DB-sourced tools that open a short-lived AsyncEngine inside a
  per-call event loop via `_run` (`:69`) — an asyncpg engine cannot
  be shared across loops. Every tool is wrapped by `_policy_checked`
  (`:150`) which calls the guardrail service's policy-gate endpoint
  before dispatching.
- `services/system_generator/app/services/resource_analyzer.py` —
  the underlying DB/HTTP resource aggregation used by both the prompt
  builder (`build_workspace_context`) and the DB-sourced tools.

Memory, guardrails, budget, harness:

- `services/system_generator/app/services/memory_manager.py` — LLM-driven
  memory extraction (invokes a Bedrock model with
  `EXTRACTION_PROMPT` at :39), relevance scoring, TTL by category
  (`CATEGORY_TTL` at :29). Storage limits default to 100 MB global /
  10 MB workspace.
- `services/system_generator/app/services/multilevel_memory.py` —
  three-tier retrieval (system 10 % / MOB design notes 20 % / persona
  70 %) summed to a 4000-token default budget
  (`MultiLevelMemoryManager.get_all_relevant_memories` at :40).
- `services/system_generator/app/services/guardrail_checker.py` —
  thin httpx client to the guardrail service. `check_guardrails` at
  :15 (input + output), `check_tool_call` at :58 (policy gate). Both
  **fail open** on any HTTP or network error — see Gotchas.
- `services/system_generator/app/services/budget_tracker.py` —
  `init_budget`, `record_usage`, `get_budget`, `extend_budget`. Exceeded
  sessions flip `status=budget_exceeded` and stamp `paused_at`.
- `services/system_generator/app/services/harness_runtime.py` — loads
  the agent's harness row, validates input against `input_spec`
  (format/max_length/required_fields) and output against `output_spec`
  (:70+). `_apply_harness` in the engine wraps every turn.
- `services/system_generator/app/services/proposal_builder.py` —
  regex-extracts ```proposal``` blocks (:24), upgrades v1 payloads to
  ProposalV2 (:54), persists with projections for legacy readers.
- `services/system_generator/app/services/proposal_scanner.py` —
  UNRESOLVED_SKILL / UNRESOLVED_MCP / UNRESOLVED_RESOURCE / INVALID_ENTRY
  / MISSING_GUARDRAIL / COST_OVER_BUDGET / MODEL_NOT_ALLOWED /
  SKILL_OVERLOAD findings.

Frontend:

- `frontend/packages/api-client/src/hooks/useExpertAgent.ts` — config
  read/write hook (`useExpertAgentConfig`, `useSaveExpertAgentConfig`).
  Note: this is about `expert_agent_configs`, not the chat.
- `frontend/packages/user-portal/src/features/studio/StudioPage.tsx` —
  the chat surface. Drives `POST /api/v1/sessions/{id}/stream` via
  `fetch` with `method: 'POST'` (`:268`), reads the body stream via
  `ReadableStream` / `TextDecoder`, splits on `\n`, parses JSON on
  `data:` lines, and triggers `refetchProposal()` on receiving
  `event: proposal` (`:302`).
- `frontend/packages/user-portal/src/features/assistants/` — admin
  surface for creating reusable assistants built from confirmed systems.

## API surface

Sessions:

- `POST /api/v1/sessions` — create a session. Body:
  `{workspace_id, initial_message?}`. If `initial_message` is non-empty
  the engine runs the first turn synchronously before committing; proposal
  extraction and persistence happen in the same transaction.
- `GET /api/v1/sessions` — list the caller's sessions
  (optionally filtered by `workspace_id`, 20 most recent first).
- `GET /api/v1/sessions/{id}` — fetch one session including full
  `messages[]`.
- `POST /api/v1/sessions/{id}/message` — synchronous (non-streaming) turn;
  returns the full updated session payload once the model finishes.
- `POST /api/v1/sessions/{id}/stream` — **SSE streaming turn** (POST, not
  GET — body carries `{content}`). Emits the events listed under Gotchas.
- `GET /api/v1/sessions/{id}/budget` — current `session_budgets` row.
- `POST /api/v1/sessions/{id}/budget/extend` — admin-approved budget
  bump; resets `status` to `active`.
- `GET /api/v1/sessions/context/{workspace_id}` — the same workspace
  context the agent sees (agents, MOBs, bound skills, guardrails, MCPs,
  KBs, data sources, AWS resource count). Powers the Studio sidebar.
- `POST /api/v1/sessions/{id}/checkpoints`, `GET ...`,
  `POST /rollback/{checkpoint_id}` — manual conversation checkpoints.

Proposals:

- `GET /api/v1/proposals?workspace_id=...` — summary list (newest-first,
  50 max). No architecture/orchestration in the response — use the
  detail endpoint.
- `GET /api/v1/proposals/{id}` — full ProposalV2.
- `PUT /api/v1/proposals/{id}` — persist an edited body. If the
  proposal was `confirmed`, any write reverts it to `draft`.
- `POST /api/v1/proposals/{id}/scan` — run the pre-confirm scanner;
  returns `{proposal_id, has_critical, findings[]}` — UIs must unwrap
  `.findings`, not treat the response as a bare array.
- `POST /api/v1/proposals/{id}/confirm?force=false` — confirm. Blocks
  with HTTP 400 and the full findings payload if `has_critical` is true
  unless `?force=true` is passed (admin override; logged).

Memory:

- `GET /api/v1/memory?scope=global|workspace&workspace_id=...&category=...`
- `DELETE /api/v1/memory/{memory_id}`, `DELETE /api/v1/memory?scope=...`
- `GET/PUT/DELETE /api/v1/memory/admin/quotas[/{department}]` — role
  level <= 1 only.

## Request flow

One streaming turn through `POST /api/v1/sessions/{id}/stream`. Grounded
in the actual code path of `stream_message`
(`expert_agent_engine.py:439`).

1. **Route entry.** FastAPI dispatches the request to
   `routers/sessions.py:121`. `StreamingResponse` is returned with
   `media_type="text/event-stream"` and `X-Accel-Buffering: no` so
   upstream proxies do not coalesce events.
2. **Session load.** `stream_message` SELECTs the session row
   (`expert_agent_engine.py:446`). Missing row -> yields a single
   `error` event and returns. The messages JSONB is decoded (it arrives
   as a Python list already when using asyncpg's json codec; the engine
   defensively handles both).
3. **User message append.** The incoming `content` is appended to
   `messages` as `{"role": "user", "content": ..., "timestamp": now}`
   (`:463`). This in-memory list is what the engine rewrites on commit.
4. **Input guardrail check.** `check_guardrails(content, scope_type="input",
   workspace_id=...)` POSTs to the guardrail service. On any failure the
   check is fail-open (`guardrail_checker.py:52`). On a violation the
   engine yields `guardrail_blocked`, appends a canned assistant refusal,
   UPDATEs the session, yields `done`, and returns (`:469-481`).
5. **Input harness check.** `_apply_harness(session, session_id,
   agent_id=session_id, content, "")` loads the harness row for the
   acting agent (here the session acts as its own agent id) and runs
   `validate_input` (`harness_runtime.py`). On block, yields
   `harness_blocked` and returns (:484-495). Harness errors are logged
   and treated as non-blocking.
6. **Config, context, memory assembly.** Engine loads:
   - `_load_expert_config(session, workspace_id)` -> `model_id`, optional
     custom prompt, temperature, max_tokens (:141).
   - `build_workspace_context(workspace_id, user_id, redis_client)` ->
     JSON snapshot of agents/MOBs/skills/guardrails/data sources/KBs/
     MCPs/allowed models + `aws_resources` (`resource_analyzer.py`,
     cached through Redis).
   - `MultiLevelMemoryManager.get_all_relevant_memories(user_id,
     workspace_id)` -> formatted markdown for injection (4000-token
     three-tier budget split 10/20/70).
7. **Prompt assembly.** `build_system_prompt(context, custom_prompt,
   memories)` produces the final system prompt
   (`prompt_assembler.py:6`), including the MANDATORY-BEFORE-PROPOSING
   resource-inspection instructions.
8. **Tool context + agent construction.** `set_tool_context(user_id,
   workspace_id, agent_id="", session_id, session_factory=...)` writes
   module-level state that every @tool reads (`agent_tools.py:42`).
   `_build_agent` wires a Strands `Agent` over the `BedrockModel`, the
   12-item `EXPERT_TOOLS` list, and a `SlidingWindowConversationManager`
   (window=20) (`expert_agent_engine.py:115`).
9. **History restore.** All prior messages except the just-appended user
   turn are replayed into `agent.messages` in Strands' native content-
   list shape (`:510-514`).
10. **Stream the response.** `async for event in agent.stream_async(content)`
    drives the Bedrock inference. Each event with a `data` key is a text
    chunk; the engine yields `{"event": "chunk", "data": chunk}` which
    the router formats as `event: chunk\ndata: <json>\n\n` (:518-522).
    **Tool-call round-trips happen inside `stream_async`** — when the
    model emits a tool_use block, Strands invokes the @tool function
    (which first goes through `_policy_gate_check_sync` -> policy gate
    HTTP call -> fail-open on error), returns the tool result as a
    `tool_result` content block to the model, and continues streaming
    the assistant's follow-up text. The engine sees only the
    `data` text chunks; tool I/O is not surfaced as SSE events today.
11. **Token accounting.** After streaming completes, the engine pulls
    usage from `agent._last_usage` (or estimates from char-count / 4 as
    a fallback), calls `record_usage(session_id, input_tokens,
    output_tokens)` which atomically updates `harness.session_budgets`,
    flips `status=budget_exceeded` if applicable, and yields a `budget`
    SSE event (`:526-535`).
12. **Output harness + guardrail.** `_apply_harness` again for output
    warnings (yields `harness_warning` on non-empty warnings);
    `check_guardrails(..., scope_type="output")` blocks by replacing
    the assistant text with a canned filter message and yielding
    `guardrail_blocked` (:542-553).
13. **Proposal extraction + persistence.** `extract_proposal(assistant_text)`
    regex-matches a ```proposal``` code block (`proposal_builder.py:24`).
    On a hit, `create_proposal` persists the ProposalV2 body (v1 -> v2
    upgrade if needed) into `system_proposals`, sets the session's
    `proposal_id`, and yields `proposal` carrying the new
    `{proposal_id}` (:558-563). The frontend reacts by calling
    `refetchProposal()`.
14. **Memory extraction + commit + done.** Every 6 messages (i.e. every
    3rd user->assistant pair) — or whenever a proposal was emitted —
    `MultiLevelMemoryManager.extract_and_store` is invoked; it's
    non-fatal on failure (:566-571). Finally the engine UPDATEs the
    session row (`messages` JSONB, `status`, `proposal_id`), commits,
    and yields `done` carrying `{session_id, proposal_id?}` so the
    client can terminate its reader cleanly.

## Extending this feature

**Add a new tool.** Write a function in `services/agent_tools.py`
decorated with `@tool` from `strands` and `@_policy_checked("<name>")`
(this gives you a free policy-gate hook). Use `_headers()` for sibling-
service auth and `_current_user_id` / `_current_workspace_id` /
`_current_session_id` for context. If the tool needs Postgres, wrap the
async call with `_run(lambda s: coro(s, ...))` — do NOT reuse a shared
engine across the Strands sync call path (see docstring at
`agent_tools.py:69`). Finally, add the function to `EXPERT_TOOLS` in
`expert_agent_engine.py:46`.

**Add a new SSE event type.** Decide where in `stream_message` the event
fires. `yield {"event": "<name>", "data": <json-string>}` — the router
(`sessions.py:131`) already passes unknown event types through verbatim,
so no router change is required. Document the shape in this file and
teach the frontend reader (`StudioPage.tsx` around :302) to branch on
`line.startsWith('event: <name>')`. Don't forget to emit the event
before `done`.

**Add a new persona.** Create
`services/expert_engine/personas/<name>.py`. For a Bedrock-driven
persona mirror `package_repair.py`: define an LLM loop, wrap your
tools via `strands_bindings` (or create a sibling bindings module),
and — if it's an async job rather than a chat — add a Redis queue
key and a worker loop analogous to `worker.py`. Register the worker in
`main.py` lifespan so it rides on the same event loop. If the persona
is chat-style, add a new router mirroring `routers/sessions.py` and
expose it in `create_app`.

**Change memory extraction cadence.** Two call sites in
`expert_agent_engine.py` both read `len(messages) % 6 == 0` (:404 for
`send_message`, :566 for `stream_message`). Change the modulus to
extract more or less often; remember that every turn adds TWO entries
(user + assistant), so `% 6` is every 3rd turn, `% 4` is every 2nd,
`% 2` is every turn. For token-budget-aware extraction instead, swap
the modulus check for a predicate that reads
`MultiLevelMemoryManager` stats or the session's `session_budgets`
row and pair the cadence with `record_usage` results to avoid
extracting on turns that are already close to the budget ceiling.

## Gotchas

- **Guardrails fail open.** `check_guardrails` and the policy gate both
  ALLOW on any HTTP or network error (`guardrail_checker.py:51`,
  `agent_tools.py:145`). This is intentional — the Expert Agent must
  stay functional when the guardrail service is down — but it means
  you cannot rely on guardrail coverage alone for compliance. Add
  service-health alerts and treat a silent guardrail outage as a
  security incident.
- **SSE is POST-based, not GET.** The stream endpoint is
  `POST /api/v1/sessions/{id}/stream` because the message body carries
  the user's turn. `EventSource` cannot be used — the frontend uses
  `fetch` + `ReadableStream.getReader()` +
  `TextDecoder` (`StudioPage.tsx:268-307`). Anything proxying this
  traffic must allow POST SSE.
- **`X-Accel-Buffering: no` is required.** Set by the router at
  `sessions.py:147`. Without it, nginx/ALB buffers the entire response
  and the user sees nothing until the turn finishes. If you introduce
  a new streaming endpoint, copy this header.
- **Memory extraction is every 3rd turn, not every turn.** `% 6 == 0`
  check at `expert_agent_engine.py:404` and `:566`. If you expect to
  see a memory row immediately after a single message you'll be waiting
  a while.
- **`proposal_id` visibility.** The `proposal` SSE event carries only
  `{proposal_id}`. The frontend must fetch `GET /proposals/{id}` to
  render details. Don't expect the full ProposalV2 to appear inline.
- **Scan envelope shape.** `POST /proposals/{id}/scan` returns
  `{proposal_id, has_critical, findings[]}` — not a bare findings array.
  Frontend code that treats the response as an array will crash. Same
  envelope is returned inside a 400 body when `confirm` blocks on
  CRITICAL findings (`proposals.py:276-283`).
- **asyncpg rollback pattern.** Every `try/except` around
  `session.execute` must call `await session.rollback()` before any
  further query, or the transaction stays poisoned and the next
  statement 500s. This applies to guardrail fall-throughs, budget
  writes, memory extraction, and proposal creation. Audit new code
  paths accordingly.
- **Strands event loop isolation for DB tools.** An asyncpg engine
  carries loop-bound Futures. DB-sourced tools build a per-call engine
  inside a fresh event loop via `_run` (`agent_tools.py:69`) and
  dispose it before loop close — do NOT try to reuse
  `app.state.session_factory` inside a tool, it will raise
  `Future attached to a different loop`.
- **Tool I/O is not surfaced as SSE.** Tool-call round-trips happen
  inside `agent.stream_async` and only produce `chunk` events
  containing the assistant's eventual prose. If you need tool-call
  observability, emit a custom SSE event from a Strands callback or
  wrap the tool itself to `yield` structured events before calling
  the underlying function. Policy-gate denials return a string
  tool result (`agent_tools.py:157`) which the model will usually
  apologize about in prose — they don't raise a `harness_blocked`
  event.
- **Budget fallback estimation is coarse.** When
  `agent._last_usage` is absent, the engine estimates tokens as
  `len(text) // 4` (`expert_agent_engine.py:531-533`). That's
  order-of-magnitude correct for English but wildly wrong for
  code-heavy proposals, so `session_budgets` row can drift from true
  Bedrock usage. Reconcile with Bedrock's CloudWatch metrics if you
  need exact numbers.
