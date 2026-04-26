-- Migration 018: Drop the broken updated_at trigger on generator.agent_memories.
--
-- The table was defined with last_accessed_at but no updated_at column; the
-- trigger was wired to generator.set_updated_at() which sets NEW.updated_at,
-- so every UPDATE aborts with "record 'new' has no field 'updated_at'".
-- This breaks the Expert Agent chat path: MemoryManager's
--   UPDATE generator.agent_memories SET last_accessed_at = NOW() ...
-- poisons the session and the follow-up UPDATE to generator.generation_sessions
-- (which persists the chat turn) fails with InFailedSQLTransactionError. The
-- user sees "I encountered an issue. Please try again."
--
-- There is no updated_at semantics on this table — created_at is immutable,
-- last_accessed_at is explicitly updated by the service. Dropping the trigger
-- is the correct fix (rather than adding a spurious column).
--
-- Idempotent via DROP TRIGGER IF EXISTS.

BEGIN;

DROP TRIGGER IF EXISTS trg_agent_memories_updated_at ON generator.agent_memories;

COMMIT;
