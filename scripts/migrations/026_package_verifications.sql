-- Phase 5.4: persist package verification results.
--
-- A verification exercises the generated code in an AgentCore
-- Code Interpreter sandbox (imports resolve, entry-point is callable,
-- per-agent modules compile). Sign Off gates on a passing verification
-- against the CURRENT content hash — editing a file invalidates the
-- prior verification the same way it invalidates the signature.
--
-- One package can have many verification runs (user clicks Verify
-- repeatedly while iterating). We surface the latest run on the UI
-- but keep history for debugging / audit.

CREATE TABLE IF NOT EXISTS deployments.package_verifications (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    pkg_id          UUID        NOT NULL,
    -- Hash the verification was run against. If the user edits a file
    -- after verifying, this hash no longer matches the package row's
    -- current content_hash and the Sign gate re-requires Verify.
    content_hash    VARCHAR(128) NOT NULL,
    passed          BOOLEAN      NOT NULL,
    probes          JSONB        NOT NULL DEFAULT '[]'::jsonb,
    duration_ms     INTEGER,
    error           TEXT,
    verified_at     TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    verified_by     UUID,

    CONSTRAINT fk_pkgver_pkg
        FOREIGN KEY (pkg_id) REFERENCES deployments.deployment_packages (pkg_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_pkgver_pkg_id
    ON deployments.package_verifications (pkg_id, verified_at DESC);

CREATE INDEX IF NOT EXISTS idx_pkgver_hash
    ON deployments.package_verifications (pkg_id, content_hash)
    WHERE passed = TRUE;

COMMENT ON TABLE deployments.package_verifications IS
    'Sandboxed execution probes for a package (Phase 5.4). Sign Off gates on a passing row where content_hash matches the package''s current hash.';
