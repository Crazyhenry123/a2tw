-- Per product decision: guardrails are authored exclusively by the
-- global admin via the UI. The seed previously INSERTed 10 demo
-- guardrails (5 mandatory, 5 optional) tied to fake owner ids, which
-- the Expert Agent then picked up as "admin-enforced" even though no
-- admin had actually authored them. That made the generated-system
-- guardrail bindings read as auto-seeded clutter rather than real
-- policy.
--
-- Drop every seeded guardrail row. Bindings in
-- ``guardrails.agent_guardrail_bindings`` that reference them are
-- removed by the FK cascade (ON DELETE CASCADE per
-- 002_guardrail_bindings.sql, verified before writing this migration).
-- Bedrock guardrail mappings in
-- ``harness.bedrock_guardrail_mappings`` are likewise cleaned.
--
-- A real global admin pushing a guardrail via POST /guardrails will
-- insert fresh rows with their own owner_id. On dev this means the
-- catalog starts empty until an admin adds one — which matches the
-- user's mental model ("only admin-pushed guardrails are valid").

BEGIN;

-- Cascade-safe delete. FK on agent_guardrail_bindings is CASCADE;
-- bedrock_guardrail_mappings needs an explicit clean since its FK
-- to a2tw guardrail ids is via a join table (harness schema).
DELETE FROM harness.bedrock_guardrail_mappings
 WHERE a2tw_guardrail_id IN (
    SELECT id FROM guardrails.guardrail_configs
     WHERE id::text LIKE 'd0000000-0000-0000-0050-%'
 );

DELETE FROM guardrails.guardrail_configs
 WHERE id::text LIKE 'd0000000-0000-0000-0050-%';

COMMIT;
