# Phase 0 Pre-flight — Production-Grade Artifact Templates

**Date:** 2026-04-25
**Worktree:** `prod-grade-artifact-templates`
**Status:** closed — all three investigations resolved, decisions locked.

## Context

The package generator produces non-production artifacts (empty SKILL.md,
syntax-broken Python, skills authorized by dept admin not adopted). Plan
splits into 7 backend phases + 5 frontend phases + a cross-cutting per-phase
review+E2E gate. Before Phase 1 (SkillResolver + authorization), three
read-only investigations were required.

## P.1 — Tool Studio frontmatter status

**Finding:** No server-side or frontend code parses/emits frontmatter today.
`skill_versions.definition` is written as a free-form dict; tests show only
`{"code_artifact_s3_key": ...}`. Tool Studio has no UI for authoring
SKILL.md — skill pages are review/approval only. Skills are created via raw
JSON API calls.

**Decision:** Phase 6 grows to **~2.5 days** — it is not just validation,
it is a minimal skill-authoring surface (modal/page, paste SKILL.md,
validate frontmatter at save+approval, persist to
`skill_versions.definition.prompt_template`).

## P.2 — AgentCore SDK surface

**Finding:** `bedrock-agentcore>=0.1` pinned, installed 1.5.0.
`BedrockAgentCoreApp` is a Starlette wrapper — no native
`gatewayIdentifier` param. Gateway tool discovery is env-driven at cold
start (`AGENTCORE_RUNTIME_URL`). Per-user identity supported via
`@requires_access_token` decorator + `IdentityClient.get_workload_access_token(...)`.

**Decisions:**
- (A) `a2tw_runtime.gateway.tools.load_gateway_tools(allowlist)` bootstraps
  via MCP `ListTools` at cold start. Not a one-liner; ~50 LoC including
  error handling.
- (B) Per-user OAuth: wrap skill tool bodies with `@requires_access_token`;
  token available via `BedrockAgentCoreContext.get_workload_access_token()`.

## P.3 — Blast radius

**Finding:** Dev RDS, 14 proposals, status `{draft, confirmed}`.

| Metric | Count |
|---|---:|
| Total proposals | 14 |
| With skill references | 5 |
| Would pass Phase 1 gate | **0** |
| Fail: skill ref not found | 5 |
| Fail: not approved | 0 |
| Fail: not selected in dept | 0 |

**Root cause:** every skill reference is a slug string (`"pdf"`, `"pptx"`,
`"docx"`), not a UUID. The `skills.skills` table is empty; there's no row
to match by any key. The proposal author persona has been emitting
free-form slugs.

## Locked decisions going into Phase 1

1. **Ref-shape normalization — Option C:** proposal author persona emits
   UUIDs drawn from the authorized catalog; slug refs produce a
   `NOT_UUID` failure reason with a hint to the repair persona.
2. **No feature flag on the Phase 1 gate:** hard-on from day one. Blast
   radius in dev is already "nothing passes today," so turning the gate
   on is not a regression — it forces correctness on the next rebuild.
3. **Phase 6 scope grows to ~2.5 days:** adds a minimal skill-authoring
   surface in Tool Studio plus the validator.
4. **Legacy-proposal migration helper** shipped with Phase 1: admin-run
   script that scans existing proposals, finds slug refs, offers
   best-guess UUID mappings from the dept's selected skills, saves as a
   draft revision for user review. Not auto-applied.
5. **Phase 5 repair persona `swap_skill` tool accepts slug-or-UUID as
   `old_ref`** and resolves against the proposal body.

## Next action

Phase 1 implementation: `SkillResolver` module + typed error types +
package builder delegation + router 422 mapping + unit tests.
