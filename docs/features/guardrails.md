# Guardrails

## Concept

Guardrails are A2TW's two-layer content-safety surface wrapped around the
Expert Agent and any deployed agent that opts in. The first layer is a local
Python regex engine that fires on well-known PII shapes (SSN, email, phone,
Luhn-validated credit cards) and prompt-injection signatures ("ignore previous
instructions", role-play, system-prompt overrides, data exfil). The second
layer is Amazon Bedrock Guardrails — semantic content filters, denied topics,
managed + custom word filters, PII entity blocking/anonymization, and
contextual-grounding scoring. The `guardrail` service (port 8006, schema
`guardrails`) owns the config lifecycle: admins author configs in the UI, sync
pushes them to Bedrock where a versioned snapshot makes the policy immutable,
and downstream services evaluate traffic through `/guardrails/evaluate`. Since
migration 025 the DB has no seeded demo guardrails — the catalog is empty until
a global admin creates one.

## Data model

All guardrail config, bindings, and violation history live in schema
`guardrails`. The Bedrock sync mapping and policy/decision audit live in schema
`harness` (cross-cutting governance).

| Table | Purpose | Key columns |
|---|---|---|
| `guardrails.guardrail_configs` | Admin-authored policy definitions | `id`, `owner_id`, `scope_type` (`input` / `output` / `behavioral`), `name`, `rules` JSONB, `is_mandatory` |
| `guardrails.agent_guardrail_bindings` | Which guardrails apply to which agent | `agent_id`, `guardrail_id`, `bound_at` (PK on pair, FK cascade to `guardrail_configs`) |
| `guardrails.guardrail_violations` | Immutable violation log | `id`, `guardrail_id`, `agent_id`, `scope_type`, `violation_detail` JSONB, `occurred_at` |
| `harness.bedrock_guardrail_mappings` | A2TW id -> Bedrock id + version | `a2tw_guardrail_id` (UNIQUE), `bedrock_guardrail_id`, `bedrock_version`, `synced_at` |
| `harness.cedar_policies` | Compiled Cedar for tool-call gating | `guardrail_id`, `cedar_text`, `policy_store_id`, `agentcore_policy_id`, `scope_level`, `status` |
| `harness.tool_call_decisions` | Policy-gate audit trail | `agent_id`, `session_id`, `tool_name`, `tool_args`, `decision` (ALLOW/DENY/DEFER/STEP_UP/MODIFY), `policy_ids`, `reason`, `latency_ms` |

All five Bedrock policy blocks are stored packed into `guardrail_configs.rules`
JSONB under well-known keys. See `guardrail_service.py:381`
(`BEDROCK_POLICY_KEYS`) for the canonical list.

### Bedrock policy types

| Policy block | `rules` key | Shape | Scope |
|---|---|---|---|
| Content filters | `content_filters` | list of `{type, input_strength, output_strength}` where type is one of `SEXUAL`, `VIOLENCE`, `HATE`, `INSULTS`, `MISCONDUCT`, `PROMPT_ATTACK`; strength is one of `NONE`, `LOW`, `MEDIUM`, `HIGH` | input + output |
| Denied topics | `denied_topics` | list of `{name, definition, examples[<=5]}`; semantic match | input + output |
| Word filters | `word_filters` | `{managed_word_lists: [PROFANITY], custom_words: [...]}` | input + output |
| Sensitive info | `sensitive_info_filters` | `{pii_entities: [{type, action: BLOCK or ANONYMIZE}], regex_patterns: [...]}` — 30 Bedrock PII types (EMAIL, US_SOCIAL_SECURITY_NUMBER, AWS_ACCESS_KEY, etc.) | input + output |
| Contextual grounding | `contextual_grounding` | `{grounding_threshold, relevance_threshold}` (0-1) | output only |

Schema models are in `services/guardrail/app/schemas/guardrails.py:14-57`.
`PROMPT_ATTACK` is special-cased at sync time — Bedrock rejects any
`outputStrength` other than `NONE` for that type
(`guardrail_service.py:310`).

## Key files

- `services/guardrail/app/main.py:53` — mounts `health`, `evaluation`,
  `guardrails`, `guardrails-meta`, `cedar_policies`, `policy_gate` routers
  under `/api/v1`.
- `services/guardrail/app/routers/guardrails.py` — CRUD + agent binding +
  meta endpoints (`violations`, `mandatory`, `sync/{id}`).
- `services/guardrail/app/routers/evaluation.py:90` — the hot path. Resolves
  workspace-attached rules via `_resolve_enabled_rules` and calls the
  evaluator.
- `services/guardrail/app/routers/cedar_policies.py` — Cedar policy CRUD,
  compile, push to AgentCore. Scope enforcement by role
  (`ALLOWED_SCOPES_BY_LEVEL` at line 32).
- `services/guardrail/app/routers/policy_gate.py` — tool-call evaluation,
  decision audit, AgentCore sync.
- `services/guardrail/app/routers/governance.py` — legacy read-only mirror
  of `meta_router` endpoints.
- `services/guardrail/app/services/content_evaluator.py:45` — merges local +
  Bedrock results, masks PII matches, prefers Bedrock's masked `output_text`
  when present.
- `services/guardrail/app/services/local_rule_engine.py` — regex patterns +
  Luhn check. `check_pii`, `check_injection`, `check_all` require explicit
  allowlists; `None` means "no rules fire."
- `services/guardrail/app/services/guardrail_service.py:280` —
  `sync_to_bedrock`: boto3 control-plane call that builds the policy blocks,
  creates or updates the Bedrock guardrail, cuts a new version, and upserts
  the mapping row.
- `services/guardrail/app/services/cedar_compiler.py` — turns guardrail
  configs into Cedar policy text.
- `services/guardrail/app/services/policy_gate.py` — Cedar evaluation for
  tool calls; writes `harness.tool_call_decisions`.
- `services/system_generator/app/services/guardrail_checker.py:15` — caller
  side. `check_guardrails` posts to `/api/v1/guardrails/evaluate`; 5-second
  timeout; fails open.
- `services/system_generator/app/services/expert_agent_engine.py:277,382,466,548`
  — four call sites: input + output checks for both the synchronous and SSE
  paths. SSE path emits the `guardrail_blocked` event at lines 471 and 553.
- `packages/a2tw_common/a2tw_common/clients/aws/bedrock_guardrails.py` —
  thin async wrapper over `boto3.client('bedrock')` (control plane) and
  `bedrock-runtime` (`apply_guardrail`). Returns `GuardrailEvalResult` with
  `.safe`, `.violations`, `.output_text`.

## API surface

All routes mounted under `/api/v1`. Dev auth via `X-Dev-User-Id` header.

### Admin UI — guardrail CRUD (`services/guardrail/app/routers/guardrails.py`)

| Method | Path | Role | Notes |
|---|---|---|---|
| `POST` | `/guardrails` | write perm on `guardrails:manage` | Create config; packs policy blocks into `rules` JSONB |
| `GET` | `/guardrails` | any | Global admin sees all; others only Bedrock-synced + their own + mandatory |
| `GET` | `/guardrails/{id}` | any | Same visibility rule as list |
| `PATCH` | `/guardrails/{id}` | write perm | Ownership verified for non-admin (`role_level > 1`) |
| `DELETE` | `/guardrails/{id}` | write perm | Cascade removes bindings + mappings |
| `PUT` | `/guardrails/{id}/agents/{agent_id}` | write perm | Idempotent bind |
| `DELETE` | `/guardrails/{id}/agents/{agent_id}` | write perm | Unbind |
| `GET` | `/guardrails/agents/{agent_id}/guardrails` | any | List guardrails bound to an agent |
| `GET` | `/guardrails-meta/violations` | any | Filter by `guardrail_id` / `agent_id`; limit <= 200 |
| `GET` | `/guardrails-meta/mandatory` | any | Role-filtered; non-admin only sees synced |
| `POST` | `/guardrails-meta/sync/{id}` | global admin only (`role_level <= 1` check at `guardrails.py:146`) | Push config to Bedrock, cut version, upsert mapping |

### Service plane — evaluation (`services/guardrail/app/routers/evaluation.py`)

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/guardrails/evaluate` | Two-layer check. Body: `content`, `scope_type`, optional `bedrock_guardrail_id`, `workspace_id`, `scan_all_rules`. Persists violations if `bedrock_guardrail_id` given. |
| `POST` | `/guardrails/scan-prompt` | Standalone manual audit — always runs the full local rule set. Returns `risk_score` in [0, 1]. |
| `GET` | `/guardrails/bedrock` | Lists raw Bedrock guardrails (passthrough to control plane). |

### Cedar + policy gate (Cedar policies and tool-call decisions)

- `POST /cedar-policies`, `GET /cedar-policies`, `GET/PATCH/DELETE /cedar-policies/{id}` — scope-gated CRUD.
- `POST /cedar-policies/{id}/activate`, `/deactivate`, `/push` — lifecycle + AgentCore push.
- `POST /cedar-policies/compile` — compile guardrail -> Cedar text.
- `POST /guardrails/policy-gate/evaluate` — tool-call decision. Called by Expert Agent's `check_tool_call` (`guardrail_checker.py:58`).
- `GET /guardrails/policy-gate/decisions[/{id}]` — audit trail.
- `POST /guardrails/policy-gate/sync` — pull decisions from AgentCore.

## Request flow

### Input evaluation during an Expert Agent turn

```
user HTTP                         system_generator                         guardrail svc (:8006)                 Bedrock
    |                                     |                                         |                              |
    |--- POST /sessions/{id}/messages --->|                                         |                              |
    |                                     | check_guardrails(content,               |                              |
    |                                     |   scope_type="input", workspace_id)     |                              |
    |                                     |-- POST /api/v1/guardrails/evaluate ---->|                              |
    |                                     |                                         | _resolve_enabled_rules       |
    |                                     |                                         |   SELECT gc.rules WHERE      |
    |                                     |                                         |   is_mandatory OR owner=ws   |
    |                                     |                                         | LocalRuleEngine.check_pii    |
    |                                     |                                         | LocalRuleEngine.check_injection
    |                                     |                                         | if bedrock_guardrail_id:     |
    |                                     |                                         |--- apply_guardrail --------->|
    |                                     |                                         |<-- action, violations -------|
    |                                     |                                         | record_violation per finding |
    |                                     |<------ {safe, violations, processed} ---|                              |
    |                                     | if not safe:                            |                              |
    |                                     |   append blocked-message to session     |                              |
    |                                     |   SSE emit guardrail_blocked            |                              |
    |                                     |   return (skip Bedrock Converse)        |                              |
    |<-- session state / SSE stream ------|                                         |                              |
```

`check_guardrails` times out at 5 s and fails open
(`guardrail_checker.py:54`). If the service returns non-200 or raises, the
caller gets `{"safe": True, ...}` and the turn proceeds — availability is
chosen over enforcement. Output check at `expert_agent_engine.py:382` is the
mirror image but runs after the Bedrock Converse response.

### Sync a guardrail to Bedrock

```
admin UI                 guardrail svc                                    Bedrock (control)                  Postgres
    |                          |                                                 |                              |
    |-- POST /sync/{id} ------>|                                                 |                              |
    |                          | GuardrailService.sync_to_bedrock                |                              |
    |                          |   load config                                   |                              |
    |                          |   build params: contentPolicyConfig,            |                              |
    |                          |                 topicPolicyConfig,              |                              |
    |                          |                 sensitiveInformationPolicyConfig,|                             |
    |                          |                 wordPolicyConfig                |                              |
    |                          |   (PROMPT_ATTACK outputStrength forced to NONE) |                              |
    |                          |   if has mapping:                               |                              |
    |                          |--- update_guardrail(guardrailIdentifier=X) ---->|                              |
    |                          |--- create_guardrail_version(X) ---------------->|                              |
    |                          |   else:                                         |                              |
    |                          |--- create_guardrail(params) ------------------->|                              |
    |                          |<-- guardrailId -------------------------------  |                              |
    |                          |--- create_guardrail_version(id) --------------->|                              |
    |                          |<-- version = "N" ------------------------------ |                              |
    |                          | UPSERT harness.bedrock_guardrail_mappings ----------------------------------> |
    |<-- GuardrailResponse ----|                                                 |                              |
```

After the upsert the config's visibility flips: non-admin roles now see it in
`GET /guardrails` (previously filtered out by the `bm.bedrock_guardrail_id IS
NOT NULL` clause at `guardrail_service.py:49`).

## Extending this feature

### Add a new Bedrock policy type

1. Add a pydantic sub-model and field in `schemas/guardrails.py:14-57`, wire
   it through `GuardrailCreate`, `GuardrailUpdate`, `GuardrailResponse`.
2. Add the key to `BEDROCK_POLICY_KEYS` at `guardrail_service.py:381` so the
   packer/unpacker carries it in `rules` JSONB.
3. In `GuardrailService.sync_to_bedrock` (`guardrail_service.py:280`) emit
   the boto3 param block under the correct API name (e.g.
   `myNewPolicyConfig`) — check the Bedrock `create_guardrail` shape; use
   primary docs, boto3 param names are camelCase and diverge from our
   snake_case.
4. In `_unpack_guardrail` (`guardrail_service.py:401`) surface the field on
   the response dict so the UI can render it.
5. If the policy needs runtime enforcement beyond what `apply_guardrail`
   does, extend `ContentEvaluator.evaluate` (`content_evaluator.py:45`).

### Add a new local regex rule

1. Add the pattern to `PII_PATTERNS` or `INJECTION_PATTERNS` in
   `local_rule_engine.py:49,55`. For PII, add the new subtype string to
   `ALL_PII_SUBTYPES` (line 159).
2. For injection rules with a custom matcher or structured output (like the
   credit-card Luhn path), add a branch in `check_pii` / `check_injection`.
3. For callers that resolve rules from attached guardrails, add the enabling
   flag to `_resolve_enabled_rules` (`evaluation.py:77-86`) — e.g. a new
   `rules.detect_xyz` bool or a subtype entry in `rules.pii_types`.
4. Add a pytest case against `LocalRuleEngine` covering positive + negative
   matches (false-positive regressions bit us on credit-card — see
   `local_rule_engine.py:8-19`).

### Add a visibility rule

Visibility lives in `guardrail_service.py:33-80` (list / get). The pattern is
a role-level branch adding a `WHERE` clause to the join against
`harness.bedrock_guardrail_mappings`. To add e.g. a "dept-admin sees
unsynced configs authored by users in their department":

1. Join `identity.users` on `owner_id` and filter by `department_id`.
2. Keep the mandatory + own-owner OR clause so admins still see their own
   drafts.
3. Mirror the same filter in `get_guardrail` and `get_mandatory_guardrails`
   (line 257) — the three queries must stay consistent or you leak
   visibility through the single-GET path.
4. Ensure Cedar-policy visibility in `cedar_policies.py:32`
   (`ALLOWED_SCOPES_BY_LEVEL`) aligns with the new rule if the scope
   changes.

## Gotchas

- **Fail-open on outage.** `check_guardrails` and `check_tool_call` both
  return `{"safe": True}` / `{"decision": "ALLOW"}` on any exception or
  non-200 (`guardrail_checker.py:51-55, 85-94`). This is intentional — if
  the service is down we want chat to work — but it means an alert on the
  guardrail service is a P1, not a P3. Metrics on Bedrock apply-guardrail
  failures are logged at WARN in `content_evaluator.py:110-114`.
- **Demo guardrails gone in migration 025.** Any env that ran seed data
  before 2026-Q2 had 10 fake guardrails owned by synthetic `d0000000-...`
  ids. Migration 025 (`scripts/migrations/025_remove_seeded_guardrails.sql`)
  deletes them. Fresh installs start with zero — the catalog is empty until
  a real global admin creates one through the UI. Don't re-seed in dev; it
  puts the Expert Agent back to the "auto-enforced clutter" state that
  started the cleanup.
- **Bedrock versions are immutable.** Each sync calls
  `create_guardrail_version` and stores the returned version string in
  `harness.bedrock_guardrail_mappings.bedrock_version`. Consumers that
  cache the version (Expert Agent, deployed agents) continue pointing at
  the old version until they re-read the mapping row. If you need a new
  version applied immediately, update the caller's binding — don't try to
  mutate the existing Bedrock version. See
  `guardrail_service.py:352-365`.
- **Non-admins only see synced configs.** `list_guardrails`
  (`guardrail_service.py:46-53`) and `get_guardrail`
  (`guardrail_service.py:70-72`) both add `AND bm.bedrock_guardrail_id IS
  NOT NULL` for `role_level > 0`. If a dept admin reports "the guardrail I
  just created is missing", they're waiting on the global admin to push
  `/guardrails-meta/sync/{id}`. `get_mandatory_guardrails`
  (`guardrail_service.py:257`) applies the same filter — non-admins don't
  even see mandatory guardrails until they're synced.
- **`PROMPT_ATTACK` output strength must be `NONE`.** Bedrock rejects the
  create/update call otherwise. The sync path hard-codes this at
  `guardrail_service.py:310`; don't undo it if you see the Bedrock error
  message, the cure is worse than the symptom.
- **Local rules require opt-in allowlists.** `LocalRuleEngine.check_pii`
  and `check_injection` return empty on `None` / empty allowlist by design
  — if no workspace guardrail configures `block_pii` + `pii_types`, nothing
  fires locally. This lets workspace config drive enforcement instead of
  baseline-always-on. Tests or audit paths that want the full set should
  pass `ALL_PII_SUBTYPES` / `ALL_INJECTION_SUBTYPES`
  (`local_rule_engine.py:159,162`).
- **PII masking order matters.** In `ContentEvaluator.evaluate`
  (`content_evaluator.py:116-126`) we mask local PII matches first, then
  overwrite `processed_content` with Bedrock's `output_text` if Bedrock
  returned one. Bedrock's masking wins, which is correct — it has both
  view and anonymize actions — but it means the local `[REDACTED_*]` tokens
  you see in logs may not be what the downstream caller receives.
