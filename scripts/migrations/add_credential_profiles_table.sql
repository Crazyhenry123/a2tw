-- Migration: Add persistent credential profiles table
-- Replaces in-memory credential storage with PostgreSQL

BEGIN;

CREATE SCHEMA IF NOT EXISTS credentials;

CREATE TABLE IF NOT EXISTS credentials.credential_profiles (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID        NOT NULL,
    name            VARCHAR(200) NOT NULL,
    provider        VARCHAR(50) NOT NULL DEFAULT 'aws',
    masked_key      VARCHAR(50) NOT NULL DEFAULT '****',
    region          VARCHAR(50) NOT NULL DEFAULT 'us-east-1',
    encrypted_payload TEXT      NOT NULL,
    status          VARCHAR(20) NOT NULL DEFAULT 'valid',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_credential_user_name UNIQUE (user_id, name)
);

CREATE INDEX IF NOT EXISTS idx_credential_profiles_user_id
    ON credentials.credential_profiles (user_id);

COMMENT ON TABLE credentials.credential_profiles
    IS 'Persisted AWS credential profiles (encrypted payloads).';

COMMIT;
