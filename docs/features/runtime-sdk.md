# Runtime SDK (a2tw_runtime)

## Concept

`a2tw_runtime` is the Python SDK that lives **inside every deployed agent
package**, not inside the A2TW control-plane services. When the deployment
service packages an agent, it vendors this SDK into the zip alongside the
generated code; at cold start in the AgentCore runtime, the generated
`entry_point.py` imports `a2tw_runtime` to load MD skills off local disk,
bootstrap gateway-backed tools against the dept's AgentCore Gateway, read
per-user identity tokens, and configure JSON logging. Control-plane services
(dept-admin, proposals, deployment, auth, etc.) must not import it — the
only exception is the deployment service's `code_validator`, which re-uses
`a2tw_runtime.skills.frontmatter.parse_frontmatter` to validate SKILL.md
files at build time (`services/deployment/app/services/code_validator.py:173`).
The separation is enforced by `pyproject.toml:19`: the base install has
zero dependencies, and Strands / bedrock-agentcore / mcp only appear under
the `[runtime]` extra that generated packages install.

## Data model

None. `a2tw_runtime` is a stateless library. The only persisted artefact it
touches is the on-disk `artifacts/skills/<id>/SKILL.md` tree that the
package builder materializes under the zip root; the loader re-reads a skill
body on every invocation (`packages/a2tw_runtime/a2tw_runtime/skills/md_loader.py:116-124`)
so skill content is never cached in process memory. Correlation IDs like
`AGENTCORE_SESSION_ID` are read from env at log-emit time
(`packages/a2tw_runtime/a2tw_runtime/observability.py:40-42`).

## Key files

```
packages/a2tw_runtime/
  pyproject.toml                # hatchling; base deps = []; runtime extra pins strands-agents, bedrock-agentcore, mcp
  a2tw_runtime/
    __init__.py                 # docstring-only module; __version__ = "0.1.0"
    errors.py                   # A2TWError hierarchy (4 subclasses)
    observability.py            # configure() + JsonFormatter
    gateway/
      __init__.py               # re-exports load_gateway_tools, get_user_access_token
      tools.py                  # MCP client adapter + Strands @tool wrapping
      identity.py               # BedrockAgentCoreContext.get_workload_access_token() wrapper
    skills/
      __init__.py               # re-exports parse_frontmatter, load_md_skills, SkillFrontmatter, FrontmatterError
      frontmatter.py            # hand-rolled YAML subset parser (no PyYAML dep)
      md_loader.py              # globs skills/*/SKILL.md, wraps each as a Strands tool
  tests/                        # pytest; test_gateway_tools covers timeout + async-context errors
```

The vendoring path from control plane to deployed zip:
`build_orchestrator._a2tw_runtime_source_root()` at
`services/deployment/app/services/build_orchestrator.py:82-104` resolves
the installed SDK package dir in the deployment service image and copies
it under `a2tw_runtime/` at the zip root so the generated `from
a2tw_runtime...` imports resolve inside AgentCore
(`build_orchestrator.py:765-776`).

## API surface

All four public modules are imported from the generated `src/entry_point.py`
template (`services/deployment/app/templates/strands/v1/src/entry_point.py.j2:14-16`).

### `a2tw_runtime.observability`

```python
from a2tw_runtime.observability import configure
configure("INFO")  # idempotent; resets root logger handlers to a single JsonFormatter on stdout
```

Emits one JSON object per line with `ts`, `level`, `logger`, `msg`, optional
`exc`, and `session_id` pulled from `AGENTCORE_SESSION_ID`. The
observability service's CloudWatch Insights queries assume this shape, so
don't bolt on extra text formatters
(`packages/a2tw_runtime/a2tw_runtime/observability.py:30-55`).

### `a2tw_runtime.skills`

```python
from a2tw_runtime.skills import load_md_skills, parse_frontmatter, SkillFrontmatter
tools: list[Callable] = load_md_skills(Path("artifacts/skills"))
```

`load_md_skills(skills_dir)` globs `<skills_dir>/*/SKILL.md`, parses
frontmatter for `name` + `description`, and returns a list of Strands
`@tool(...)`-decorated callables whose body re-reads the Markdown file on
invocation (`packages/a2tw_runtime/a2tw_runtime/skills/md_loader.py:53-103`).
Tool name exposed to the model is `use_<name>` via
`SkillFrontmatter.tool_name` — the `use_` prefix is intentional so
tool-choice prompts read naturally. Duplicate tool names raise
`DuplicateSkillError` at boot; one bad frontmatter is logged and skipped.

### `a2tw_runtime.gateway`

```python
from a2tw_runtime.gateway import load_gateway_tools, get_user_access_token

tools = load_gateway_tools(
    allowlist=["skill_market_intel__00000000", "mcp_slack__..."],
    timeout_s=10.0,
)
token: str | None = get_user_access_token()
```

`load_gateway_tools` reads `AGENTCORE_GATEWAY_URL` from env, opens an MCP
SSE session, calls `tools/list`, intersects results with the build-time
allowlist, and wraps each match as a sync Strands tool
(`packages/a2tw_runtime/a2tw_runtime/gateway/tools.py:48-116`). Tools run
synchronously via `asyncio.run` per call; invocation timeouts and exceptions
are returned as `"ERROR: ..."` strings to the model rather than raised, so
one flaky tool can't crash the response.

`get_user_access_token()` returns the workload token for the current
AgentCore invocation, or `None` in local tests where `bedrock_agentcore`
isn't importable. If `AGENTCORE_SESSION_ID` is set but the SDK is missing,
it raises `IdentityError` — that combination means a broken container image
and must fail loud (`gateway/identity.py:37-52`).

### `a2tw_runtime.errors`

```python
from a2tw_runtime.errors import (
    A2TWError,                  # base
    GatewayBootstrapError,      # load_gateway_tools failed
    GatewayInvocationError,     # tool call raised (e.g. async-context misuse)
    IdentityError,              # token resolution failed
    A2TWToolError,              # tool body signalling recoverable failure to the model
)
```

Generated entry_point's catch-all distinguishes these from genuinely
unexpected exceptions (`packages/a2tw_runtime/a2tw_runtime/errors.py:1-33`).

## Request flow

1. AgentCore runtime launches the deployed container. The image runs
   `python src/entry_point.py` (or the hosted equivalent).
2. Entry point imports `a2tw_runtime.observability` and calls
   `configure("INFO")` — the root logger is pinned to JSON-per-line
   **before** any other log line (`entry_point.py.j2:14,24`).
3. Entry point calls `load_md_skills(SKILLS_DIR)` once at cold start.
   `skills_dir` is `artifacts/skills` relative to the entry file — the
   same path `PackageBuilder._materialize_resolved_skill` writes to
   (`entry_point.py.j2:32-39`).
4. For each agent module, entry point calls
   `load_gateway_tools(allowlist=ALLOWLIST_<safe_name>)`. The allowlist
   was pinned into `src/agents/<name>.py` at render time from the
   `AgentRenderCtx.gateway_allowlist` field
   (`services/deployment/app/services/render_context.py:30-35`,
   `templates/strands/v1/src/agents/agent.py.j2:19`).
5. `load_gateway_tools` reads `AGENTCORE_GATEWAY_URL`, opens an SSE
   connection to the dept's AgentCore Gateway, calls MCP `tools/list`,
   and returns one callable per allowlist hit
   (`gateway/tools.py:75-116`).
6. Strands builds the `Agent(tools=local + gateway)`. When the model
   picks a gateway tool, the wrapped callable runs `client.call_tool`
   over a fresh SSE connection (`gateway/tools.py:253-260`); the gateway
   forwards to the skill's Lambda target, which may call
   `get_user_access_token()` if it needs per-user identity.
7. The gateway response comes back as an MCP `content` payload; the
   wrapper stringifies it and returns to the model
   (`gateway/tools.py:143-145`).

## Extending this feature

**Add a new runtime error type.** Declare a new subclass in
`packages/a2tw_runtime/a2tw_runtime/errors.py`, extending `A2TWError` so
the generated entry_point's catch-all still distinguishes SDK errors.
Add a test under `tests/test_errors.py` asserting it's catchable as
`A2TWError`. Bump `__version__` in `__init__.py` and `pyproject.toml`,
and re-vendor — packages built against the old pin won't see the new
class.

**Add a new observability hook.** Extend `JsonFormatter.format` in
`observability.py` to read an additional env var or log-record attr. If
the field needs to be queryable in CloudWatch, add it to the
observability service's Insights query templates too. Keep stdlib-only:
pulling in a third-party logger bloats cold start and expands the audit
surface.

**Add a new gateway method.** Add an async method to `_MCPClientAdapter`
in `gateway/tools.py`, then surface it either as a new public function in
`gateway/__init__.py` or as an extension point in
`_build_gateway_tool`. Mirror the error-to-string pattern — don't let
gateway exceptions propagate into the Strands response. Update the stub
preamble in `services/deployment/app/services/package_verifier.py`
(around `_STUB_MODULES`, line 132-144) so verify probes see the new
attribute.

## Gotchas

- **Stub-module preamble is the air-gap escape hatch.** The Bedrock Code
  Interpreter sandbox doesn't ship `strands`, `bedrock_agentcore`, or
  `a2tw_runtime`, and pip-install per verify is slow and breaks on
  air-gapped accounts. `PackageVerifier` writes a `stubs/sitecustomize.py`
  that registers placeholder modules in `sys.modules`, then runs probes
  with `PYTHONPATH=../stubs`
  (`services/deployment/app/services/package_verifier.py:57-145,309-384`).
  If generated code starts importing a new `a2tw_runtime` symbol, extend
  the `_STUB_PREAMBLE` string or every verify run will fail with
  `AttributeError` even though the runtime itself is fine.
- **Do not import `a2tw_runtime` in control-plane services.** The only
  sanctioned cross-use is `code_validator.py:173` reusing
  `frontmatter.parse_frontmatter`. Importing gateway or skills from a
  FastAPI service would pull Strands / bedrock-agentcore into the
  control plane and defeat the separation; enforce in review.
- **Version pinning is deliberate.** The generated `pyproject.toml` pins
  an exact `a2tw-runtime` version; we never float
  (`packages/a2tw_runtime/a2tw_runtime/__init__.py:22-26`). Shipping a
  bug fix is a version bump + rebuild of in-flight proposals. Phase 7
  template-pack pinning at proposal sign time interacts with this.
- **Empty allowlist means zero gateway tools, silently.** That's by
  design: the build-time pin is the authorization surface, so we never
  inherit all dept tools on miscount (`gateway/tools.py:71-73`). If an
  agent ends up with no tools, check `AgentRenderCtx.gateway_allowlist`
  first — the skill resolver probably filtered out an unauthorized
  skill.
- **Gateway tools are sync, not async.** `load_gateway_tools` opens a
  fresh event loop per call. Invoking it from an async context raises
  `GatewayInvocationError` instead of the bare "cannot be called from a
  running event loop" RuntimeError — if a future Strands version lands
  async tools, this is the first place to revisit
  (`gateway/tools.py:167-190`).
- **Strands not importable during tests.** Both `md_loader` and
  `gateway.tools` fall back to a passthrough decorator when `import
  strands` fails so `pytest` works outside a container
  (`md_loader.py:135-157`, `gateway/tools.py:193-207`). Production
  containers always have Strands; don't rely on the passthrough in
  generated code.
