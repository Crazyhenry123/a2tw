# Code validator

## Concept

Code validation in A2TW is a **two-tier gate** on the generated Python that the deployment service emits for each package:

1. **Phase 4 — static validator** (`CodeValidator`). Runs in-process immediately after `package_builder` writes the file tree. Narrow, fast: `py_compile` for syntax, `ruff --select E,F` for undefined names / unused imports, `json.loads` for JSON files, SKILL.md frontmatter check. A package that fails any check never reaches S3 and never gets a `deployments.deployment_packages` row — router returns HTTP 422 with a structured error list.

2. **Phase 5 — sandboxed verifier** (`PackageVerifier`). Runs after the package is written to S3, when the user clicks **Verify** on a built package. Uploads the package files into a Bedrock **Code Interpreter** sandbox session and executes a handful of import probes plus an entrypoint probe. Catches the class of defect a static pass can't see — circular imports, runtime `TypeError`s on `invoke`, missing per-agent module imports.

The two tiers are complementary: Phase 4 is the build gate (blocks bad code before it ships to S3); Phase 5 is the sign gate (blocks a signed package that imports broken). See [deployment-packages.md](deployment-packages.md) for how both slot into the package lifecycle.

## Data model

### Phase 4 static validator

No persistent state. Errors are returned synchronously in the HTTP 422 body. Shape mirrors `SkillAuthorizationError` so the frontend renders both kinds of findings in the same card component:

```python
@dataclass(frozen=True)
class ValidationError:
    path: str
    message: str
    line: int | None = None
    rule: str | None = None        # py_compile / ruff / json / frontmatter
```

### Phase 5 sandboxed verifier

Results persist to `deployments.package_verifications` (migration `026_package_verifications.sql`). Columns of note:

| Column | Notes |
|--------|-------|
| `id` | UUID primary key. |
| `package_id` | FK to `deployment_packages`. |
| `status` | `passed` / `failed`. |
| `probes` | JSONB — array of per-probe results (`{name, passed, exit_code, stdout, stderr, duration_ms}`). |
| `started_at` / `finished_at` | Sandbox session window. |
| `error` | Top-level failure message if session setup crashed. |

See [03-data-model.md](../03-data-model.md) for the full migration ordering context.

## Key files

- `services/deployment/app/services/code_validator.py` — static validator. `CodeValidator.validate()` fans out per-file checks; `_check_python`, `_check_json`, `_check_skill_md`, `_run_ruff` live here. `py_compile` runs on a temp path; ruff runs as a subprocess with source piped over stdin. Frozen `ValidationError` dataclass at top.
- `services/deployment/app/services/package_verifier.py` — sandboxed verifier. `PackageVerifier.verify()` is the entry point. `_build_probes()` (line 326) constructs one import probe per Python module + one entrypoint probe. `_run_probe` (line 393) executes via boto3 `aws.codeinterpreter.v1`. `_STUB_PREAMBLE` (line 79) is the `sitecustomize.py` injection that lets `strands`, `bedrock_agentcore`, and `a2tw_runtime` import inside the air-gapped sandbox.
- `services/deployment/app/routers/packages.py` — `POST /api/v1/packages` calls `CodeValidator.validate()` after build and returns 422 on failure; `POST /api/v1/packages/{id}/verify` calls `PackageVerifier.verify()`.
- `services/deployment/app/services/package_builder.py` — the producer. What it writes is what the validator/verifier see.
- `services/deployment/tests/unit/test_code_validator.py` — 216-line test suite added in commit `61c5cda`.
- Migration `scripts/migrations/026_package_verifications.sql`.
- Dockerfile bundles `a2tw_runtime[runtime]` extra so the deployment image can resolve real imports — important because the static validator uses `py_compile` + ruff on whatever the image can see, while the verifier sidesteps this via stub modules.

## API surface

| Method | Path | Role |
|--------|------|------|
| `POST` | `/api/v1/packages` | Build + Phase-4 validate. Returns 201 on pass, 422 with `{errors: [ValidationError...]}` on fail. |
| `POST` | `/api/v1/packages/{id}/verify` | Phase-5 sandboxed verify. Writes `package_verifications` row. Returns 200 with probe results. |
| `GET` | `/api/v1/packages/{id}/verifications` | List historical verification runs. |
| `POST` | `/api/v1/packages/{id}/sign` | Sign gate. Only enabled if latest verification is `passed`. |

Verification is *not* currently streamed — probes finish in single-digit seconds each and the full run is well within a normal HTTP request budget.

## Request flow

### Phase 4 — build-time static validator

```
POST /api/v1/packages
     │
     ▼
package_builder.build()
     │  writes file tree in memory
     ▼
CodeValidator.validate(files)
     │
     ├─► per file:
     │     .py     → py_compile.compile(doraise=True)
     │              → ruff --select E,F < stdin (if ruff available)
     │     .json   → json.loads
     │     .cedar  → _looks_like_cedar heuristic only
     │     SKILL.md → a2tw_runtime.skills.frontmatter.parse_frontmatter
     │     other   → no-op
     │
     ├─► collect ValidationError list
     │
     └─► any errors?
            │
            yes ──► HTTP 422 {errors: [...]} — NO row inserted, NO S3 upload
            │
            no  ──► package_builder uploads zip to S3,
                    INSERT INTO deployments.deployment_packages
                    HTTP 201 {package_id, manifest, ...}
```

### Phase 5 — sign-time sandboxed verifier

```
POST /api/v1/packages/{id}/verify
     │
     ▼
PackageVerifier.verify(package_id)
     │  fetch manifest from DB, download files from S3
     ▼
_start_session()   → boto3 aws.codeinterpreter.v1 StartSession
     │                sessionTimeoutSeconds = 300
     │
     ▼
_upload_files()    → writeFiles, batched at 40 files per call
     │                PREPENDS _STUB_PREAMBLE to a stubs/sitecustomize.py
     │                and sets PYTHONPATH so strands / bedrock_agentcore /
     │                a2tw_runtime resolve to inert shims
     ▼
_build_probes(manifest)
     │
     ├─► import probe per Python module:
     │     cd pkg && python -c "import src.agents.<name>"
     │
     ├─► entrypoint probe:
     │     cd pkg && python -c "from src.entry_point import invoke"
     │                 (or @app.entrypoint handle / invoke — per manifest)
     │
     ▼
_run_probe() for each probe
     │  execute_command, capture stdout/stderr/exitCode
     │  passed = (exit_code == probe.expect_exit)
     │
     ▼
_stop_session()    (always, in finally — no sandbox leak)
     │
     ▼
INSERT INTO deployments.package_verifications
     {status: passed/failed, probes: [...]}
     │
     ▼
HTTP 200 {status, probes: [...]}
```

## Extending this feature

### Add a new Phase-4 static check

Edit `code_validator.py::_check_file` dispatch (around line 116). Add an extension match and implement `_check_<type>` returning `list[ValidationError]`. Keep the rule set narrow — this is a **bugs only** validator; style nits belong in lint config, not here. Update `test_code_validator.py` with coverage before merging.

### Add a new Phase-5 probe

Edit `package_verifier.py::_build_probes` (line 326). Each probe is a `Probe` dataclass with `name`, `command` (shell string run inside the sandbox cwd), and `expect_exit`. Three existing probe categories:

- Per-module import probes — iterate manifest agents.
- Entrypoint probe — one per package.
- Cedar-policy syntax probes — possible future addition (today we let AgentCore deploy catch it).

### Cover a new runtime import

If the generator starts emitting `import some_new_lib`, extend `_STUB_MODULES` in `package_verifier.py` (just below `_STUB_PREAMBLE`). The stub needs the *names* the generated code references — classes, decorators, factories — but no real behavior. Keep shims minimal; every one is a runtime dep the real AgentCore runtime must satisfy.

### Swap in a non-sandbox fallback

If Code Interpreter is unavailable (regional outage, quota), verification currently fails hard. A future fallback could run probes locally in a subprocess with `PYTHONPATH` pointing at the real installed packages. Gate it behind an env var to avoid weakening the air-gapped guarantee.

## Gotchas

- **Stub preamble is the whole point.** Verify answers "does this code import without exception", not "does it run against real Bedrock". Don't add pip-install to the flow — it's slow, fragile, and breaks on air-gapped accounts. If a generated import isn't covered by `_STUB_MODULES`, add it to the stub, not to the sandbox.
- **Ruff is optional.** If the ruff binary is missing from the deployment image, the Phase-4 validator logs a warning and skips the ruff pass. `py_compile` still runs, so syntax errors still block — but undefined-name errors slip through until someone rebuilds the image.
- **Sandbox sessions cost quota.** `_stop_session` runs in `finally` to avoid leaking a long-lived sandbox even on crashes.
- **Phase-4 is per-file, Phase-5 is per-module.** A `.py` file with a syntactic import of a missing sibling passes `py_compile` but fails Phase-5 — by design.
- **Frontend renders both kinds of findings in one card.** `ValidationError` (Phase 4) and `ProbeResult` (Phase 5) were deliberately shaped to be interchangeable — check before changing either schema.
- **Line-length rule (E501) is explicitly ignored.** Generated code tolerates long lines. Don't add it back without checking rendered output.
- **Cedar is a heuristic, not a parse.** Phase 4 uses `_looks_like_cedar`; real Cedar compilation happens at AgentCore deploy (step 4 `configure_policy` in the build pipeline). Don't assume a passing Phase-4 Cedar check means the policy is well-formed.
