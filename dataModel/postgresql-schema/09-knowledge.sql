-- =============================================================================
-- Agent2TheWorld Platform — Knowledge Base Schema
-- Schema: knowledge
-- Owner Service: Knowledge Base Service
-- Tables: knowledge_bases
-- =============================================================================

BEGIN;

-- ---------------------------------------------------------------------------
-- Schema
-- ---------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS knowledge;

-- ---------------------------------------------------------------------------
-- Trigger helper
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION knowledge.set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- ---------------------------------------------------------------------------
-- ENUMs
-- ---------------------------------------------------------------------------
CREATE TYPE knowledge.knowledge_base_status AS ENUM (
    'draft',
    'indexing',
    'ready',
    'error',
    'published'
);

CREATE TYPE knowledge.kb_owner_type AS ENUM (
    'user',
    'organization'
);

CREATE TYPE knowledge.kb_source_type AS ENUM (
    's3_path',
    'manual_upload',
    'bedrock_kb'
);

-- ---------------------------------------------------------------------------
-- Table: knowledge_bases
-- ---------------------------------------------------------------------------
CREATE TABLE knowledge.knowledge_bases (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id        UUID        NOT NULL,                            -- FK: identity.users (app-layer)
    owner_type      knowledge.kb_owner_type NOT NULL,
    name            VARCHAR(255) NOT NULL,
    description     TEXT        NOT NULL DEFAULT '',
    category        VARCHAR(100) NOT NULL DEFAULT '',
    source_type     knowledge.kb_source_type NOT NULL,
    source_config   JSONB       NOT NULL DEFAULT '{}'::jsonb,
    scope           JSONB,                                           -- For org KBs: { departments, roles }
    status          knowledge.knowledge_base_status NOT NULL DEFAULT 'draft',
    document_count  INTEGER     NOT NULL DEFAULT 0,
    bedrock_kb_id   VARCHAR(255),
    last_indexed_at TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_knowledge_bases_name_len     CHECK (char_length(name) >= 1 AND char_length(name) <= 255),
    CONSTRAINT chk_knowledge_bases_category_len CHECK (char_length(category) <= 100),
    CONSTRAINT chk_knowledge_bases_doc_count    CHECK (document_count >= 0)
);

COMMENT ON TABLE  knowledge.knowledge_bases              IS 'Knowledge base definitions for RAG retrieval.';
COMMENT ON COLUMN knowledge.knowledge_bases.owner_id     IS 'FK: identity.users (app-layer). Owner of the knowledge base.';
COMMENT ON COLUMN knowledge.knowledge_bases.source_config IS 'Source-specific config, e.g. { s3_bucket, s3_prefix } or { bedrock_kb_id }.';
COMMENT ON COLUMN knowledge.knowledge_bases.scope        IS 'For org-level KBs: { departments, roles } access scope.';
COMMENT ON COLUMN knowledge.knowledge_bases.bedrock_kb_id IS 'Amazon Bedrock Knowledge Base resource ID.';

CREATE INDEX idx_knowledge_bases_owner_id     ON knowledge.knowledge_bases (owner_id);
CREATE INDEX idx_knowledge_bases_status       ON knowledge.knowledge_bases (status);
CREATE INDEX idx_knowledge_bases_category     ON knowledge.knowledge_bases (category);
CREATE INDEX idx_knowledge_bases_owner_status ON knowledge.knowledge_bases (owner_type, status);
CREATE INDEX idx_knowledge_bases_scope        ON knowledge.knowledge_bases USING GIN (scope);

CREATE TRIGGER trg_knowledge_bases_updated_at
    BEFORE UPDATE ON knowledge.knowledge_bases
    FOR EACH ROW EXECUTE FUNCTION knowledge.set_updated_at();

COMMIT;
