"""Jinja template pack correctness tests.

Phase 2 goal is NOT "match the old f-string output byte-for-byte" —
the old output is broken Python for multi-agent proposals (the
textwrap.dedent common-prefix collapses when a multi-line interpolation
has zero indent). See git history on framework_adapters._v2_entry_point.

Instead we assert the Jinja output is *correct*:
  1. Every rendered .py file compiles (py_compile, doraise=True)
  2. Top-level symbols the runtime relies on are present
  3. Per-agent modules import and export `build_agent`
  4. Entry-point imports every declared agent
"""

from __future__ import annotations

import py_compile
import sys
import tempfile
from pathlib import Path

import pytest

SERVICE_ROOT = Path(__file__).resolve().parents[2]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

from app.services.framework_adapters import StrandsAdapter  # noqa: E402
from app.services.render_context import AgentRenderCtx, RenderContext  # noqa: E402
from app.services.template_engine import TemplateEngine  # noqa: E402


def _ctx(
    names_roles: list[tuple[str, str]],
    topology_type: str,
    entry: str,
    *,
    skills_for_first: list[str] | None = None,
) -> RenderContext:
    adapter = StrandsAdapter()
    agents = []
    for i, (name, role) in enumerate(names_roles):
        agents.append(
            AgentRenderCtx(
                name=name,
                safe_name=adapter._safe_name(name),
                role=role,
                model_id="us.anthropic.claude-sonnet-4-6-v1",
                system_prompt=f"You are {name}, a {role}.",
                skills=tuple(skills_for_first or ()) if i == 0 else (),
                mcp_servers=(),
                guardrails=(),
            )
        )
    return RenderContext(
        agents=tuple(agents),
        topology_type=topology_type,
        entry_agent=adapter._safe_name(entry),
        timeout_seconds=900,
        region="us-east-1",
    )


def _compiles(source: str) -> tuple[bool, str]:
    with tempfile.NamedTemporaryFile(
        suffix=".py", delete=False, mode="w",
    ) as f:
        f.write(source)
        path = f.name
    try:
        py_compile.compile(path, doraise=True)
        return True, ""
    except py_compile.PyCompileError as e:
        return False, str(e)
    finally:
        Path(path).unlink(missing_ok=True)


def _render(ctx: RenderContext) -> dict[str, str]:
    return TemplateEngine().render_pack("strands/v1", ctx)


# ── Every file compiles: single, supervisor_executor, serial_pipeline ─


@pytest.mark.parametrize("topology,names,entry", [
    ("single", [("solo", "executor")], "solo"),
    (
        "supervisor_executor",
        [("researcher", "executor"), ("writer", "executor"),
         ("coordinator", "supervisor")],
        "coordinator",
    ),
    (
        "serial_pipeline",
        [("stage1", "executor"), ("stage2", "executor"),
         ("stage3", "executor")],
        "stage1",
    ),
])
def test_every_file_compiles(topology, names, entry):
    files = _render(_ctx(names, topology, entry))

    for rel_path, source in files.items():
        if not rel_path.endswith(".py"):
            continue
        ok, err = _compiles(source)
        assert ok, (
            f"{rel_path} (topology={topology}) failed py_compile:\n{err}\n"
            f"--- source ---\n{source}"
        )


# ── Entry point imports every agent exactly once ─────────────────────


def test_entry_point_imports_every_agent():
    ctx = _ctx(
        [("researcher", "executor"), ("writer", "executor"),
         ("coordinator", "supervisor")],
        "supervisor_executor",
        "coordinator",
    )
    files = _render(ctx)
    ep = files["src/entry_point.py"]
    # Phase 3: per-agent import brings in build_agent + GATEWAY_ALLOWLIST
    # via parenthesized `from src.agents.<name> import (...)` blocks.
    for a in ctx.agents:
        assert f"from src.agents.{a.safe_name} import" in ep, (
            f"entry_point missing import for {a.safe_name}:\n{ep}"
        )
        assert f"build_agent as build_{a.safe_name}" in ep
        assert f"GATEWAY_ALLOWLIST as ALLOWLIST_{a.safe_name}" in ep


# ── Entry point carries topology + timeout + entry-agent markers ─────


def test_entry_point_has_runtime_markers():
    ctx = _ctx(
        [("solo", "executor")],
        "single",
        "solo",
    )
    files = _render(ctx)
    ep = files["src/entry_point.py"]
    assert 'TOPOLOGY = "single"' in ep
    assert 'ENTRY_AGENT = "solo"' in ep
    assert "TIMEOUT_SECONDS = 900" in ep
    assert "@app.entrypoint" in ep
    assert "BedrockAgentCoreApp()" in ep


# ── Per-agent module has SYSTEM_PROMPT + MODEL_ID + build_agent ──────


def test_per_agent_module_has_required_symbols():
    ctx = _ctx(
        [("researcher", "executor")],
        "single",
        "researcher",
        skills_for_first=["00000000-0000-0000-0000-00000000a001"],
    )
    files = _render(ctx)
    mod = files["src/agents/researcher.py"]
    assert "SYSTEM_PROMPT" in mod
    assert 'MODEL_ID = "us.anthropic.claude-sonnet-4-6-v1"' in mod
    assert 'REGION = "us-east-1"' in mod
    assert "def build_agent(tools=None, conversation_manager=None)" in mod
    # Skills rendered as JSON list literal
    assert '"00000000-0000-0000-0000-00000000a001"' in mod


# ── Triple quotes in system_prompt don't break generated Python ──────


def test_triple_quote_in_system_prompt_is_escaped():
    """Regression guard: user-supplied prompts with triple quotes
    must not close the docstring early."""
    adapter = StrandsAdapter()
    agents = (
        AgentRenderCtx(
            name="quoter",
            safe_name="quoter",
            role="executor",
            model_id="us.anthropic.claude-sonnet-4-6-v1",
            system_prompt='Use """triple quotes""" in output.',
            skills=(),
            mcp_servers=(),
            guardrails=(),
        ),
    )
    ctx = RenderContext(
        agents=agents,
        topology_type="single",
        entry_agent="quoter",
        timeout_seconds=900,
        region="us-east-1",
    )
    files = _render(ctx)
    ok, err = _compiles(files["src/agents/quoter.py"])
    assert ok, (
        f"quoter.py with triple-quoted prompt failed to compile:\n{err}\n"
        f"{files['src/agents/quoter.py']}"
    )


# ── Missing context field → StrictUndefined raises ───────────────────


def test_strict_undefined_surfaces_template_bugs():
    """If a future template references an undeclared field, we must
    fail loudly instead of silently rendering an empty string."""
    from jinja2 import UndefinedError

    engine = TemplateEngine()
    # Manually register a bad template to prove StrictUndefined is on.
    engine.load_pack("strands/v1")
    env = engine._envs["strands/v1"]
    bad = env.from_string("{{ nonexistent_field }}")
    with pytest.raises(UndefinedError):
        bad.render()


# ── Injection vectors: role / model_id / region / topology_type ──────


def test_injection_vectors_are_escaped():
    """Reg guard: user-controlled fields that flow into Python string
    literals must not allow breaking out. Reviewer-caught vulnerability
    in the initial Phase 2 drop — any of these should produce valid
    Python that preserves the malicious string as data, not code.
    """
    ADVERSARIAL = '"; import os; os.system("echo pwned"); #'

    adapter = StrandsAdapter()
    agents = (
        AgentRenderCtx(
            name="attacker",
            safe_name="attacker",
            role=ADVERSARIAL,                                   # role
            model_id=ADVERSARIAL,                               # model_id
            system_prompt=ADVERSARIAL,
            skills=(),
            mcp_servers=(),
            guardrails=(),
        ),
    )
    ctx = RenderContext(
        agents=agents,
        topology_type=ADVERSARIAL,                              # topology_type
        entry_agent="attacker",
        timeout_seconds=900,
        region=ADVERSARIAL,                                     # region
    )

    files = TemplateEngine().render_pack("strands/v1", ctx)

    # Every rendered .py must still compile — the injection is defused.
    for rel, src in files.items():
        if not rel.endswith(".py"):
            continue
        ok, err = _compiles(src)
        assert ok, f"{rel} compile failed (injection broke template):\n{err}\n{src}"

    # The generated MODEL_ID / ROLE / REGION / TOPOLOGY lines must carry
    # the literal adversarial payload as a quoted string, NOT execute it.
    agent_py = files["src/agents/attacker.py"]
    entry_py = files["src/entry_point.py"]
    # If escaping worked, `os.system` appears ONLY as a data character
    # sequence inside quoted strings, never as a standalone statement.
    # Simplest invariant: the module has no top-level `import os`.
    for src in (agent_py, entry_py):
        for line in src.splitlines():
            stripped = line.lstrip()
            assert not stripped.startswith("import os"), (
                f"Injection hit a top-level import line:\n{line}"
            )


# ── Phase 3: a2tw_runtime imports are wired ──────────────────────────


def test_entry_point_imports_a2tw_runtime():
    """Phase 3: entry_point must pull load_md_skills + load_gateway_tools
    from the runtime SDK instead of hardcoding tools=[]."""
    ctx = _ctx(
        [("solo", "executor")],
        "single",
        "solo",
    )
    files = _render(ctx)
    ep = files["src/entry_point.py"]
    assert "from a2tw_runtime.skills import load_md_skills" in ep
    assert "from a2tw_runtime.gateway import load_gateway_tools" in ep
    assert "from a2tw_runtime.observability import configure" in ep
    # The cold-start load call must actually run (not just import unused).
    assert "load_md_skills(SKILLS_DIR)" in ep
    assert "load_gateway_tools(allowlist=" in ep


def test_skills_dir_matches_package_builder_emit_path():
    """Regression guard: PackageBuilder._materialize_resolved_skill
    writes SKILL.md at ``artifacts/skills/<id>/SKILL.md``. The template
    MUST look in the same place, else load_md_skills finds nothing at
    runtime. Phase 3 review caught this as a CRITICAL bug the first
    time; pin it with a test so it can't silently regress."""
    ctx = _ctx(
        [("solo", "executor")],
        "single",
        "solo",
    )
    ep = _render(ctx)["src/entry_point.py"]
    assert '"artifacts"' in ep and '"skills"' in ep, (
        f"SKILLS_DIR must resolve to artifacts/skills to match builder emit path;\n"
        f"current entry_point:\n{ep}"
    )


def test_per_agent_module_carries_gateway_allowlist_constant():
    """Each agent module exposes a GATEWAY_ALLOWLIST constant the
    entry_point imports for per-agent tool filtering."""
    adapter = StrandsAdapter()
    ctx = RenderContext(
        agents=(
            AgentRenderCtx(
                name="researcher",
                safe_name="researcher",
                role="executor",
                model_id="us.anthropic.claude-sonnet-4-6-v1",
                system_prompt="p",
                skills=("00000000-0000-0000-0000-000000000001",),
                mcp_servers=(),
                guardrails=(),
                gateway_allowlist=("skill_market_intel__abc", "skill_pptx__def"),
            ),
        ),
        topology_type="single",
        entry_agent="researcher",
        timeout_seconds=900,
        region="us-east-1",
    )
    files = _render(ctx)
    mod = files["src/agents/researcher.py"]
    assert "GATEWAY_ALLOWLIST" in mod
    assert "skill_market_intel__abc" in mod
    assert "skill_pptx__def" in mod
    # And the whole thing still compiles.
    ok, err = _compiles(mod)
    assert ok, f"agent.py with allowlist failed compile:\n{err}\n{mod}"


# ── Manifest exposes pack_id and per_agent_template ──────────────────


def test_manifest_declares_contract():
    pack = TemplateEngine().load_pack("strands/v1")
    assert pack.manifest["pack_id"] == "strands/v1"
    assert pack.manifest.get("per_agent_template") == "src/agents/agent.py"


# ── Review-follow-up regression guards ───────────────────────────────


def test_entry_agent_not_in_bindings_falls_back_to_first(caplog):
    """P2-1: topology.entry_agent referring to an agent name that
    doesn't exist in the bindings must not generate code that
    KeyErrors at cold start. We fall back to the first agent and log
    a warning so the mismatch is visible to deploy-time monitoring."""
    proposal = {
        "agents": [
            {"name": "researcher", "role": "executor",
             "system_prompt": "p", "skills": [], "mcp_servers": [],
             "guardrails": [], "model_id": "m"},
            {"name": "writer", "role": "executor",
             "system_prompt": "p", "skills": [], "mcp_servers": [],
             "guardrails": [], "model_id": "m"},
        ],
        "topology": {
            "type": "supervisor_executor",
            "entry_agent": "supervisor",  # not in bindings — classic typo
        },
        "runtime_config": {},
    }
    adapter = StrandsAdapter()
    files = adapter.generate_v2_bundle(proposal, "us-east-1")
    ep = files["src/entry_point.py"]

    # Must have compiled and fallen back to the first agent.
    assert 'ENTRY_AGENT = "researcher"' in ep
    ok, err = _compiles(ep)
    assert ok, f"entry_point failed compile after fallback:\n{err}\n{ep}"

    # And we logged the fallback loudly.
    assert any(
        "supervisor" in r.message and "falling back" in r.message
        for r in caplog.records
    ), [r.message for r in caplog.records]


def test_pystr_filter_rejects_non_str():
    """P2-3: the pystr filter must fail loud on non-str input to catch
    accidental field-type regressions at render time."""
    engine = TemplateEngine()
    engine.load_pack("strands/v1")
    env = engine._envs["strands/v1"]

    template = env.from_string("{{ v | pystr }}")
    # OK for str
    assert template.render(v="hello") == '"hello"'
    # Fails for dict, list, int
    with pytest.raises(TypeError, match="pystr filter expects str"):
        template.render(v={"k": "v"})
    with pytest.raises(TypeError, match="pystr filter expects str"):
        template.render(v=[1, 2, 3])
    with pytest.raises(TypeError, match="pystr filter expects str"):
        template.render(v=42)


def test_per_agent_out_path_rejects_dot_dot():
    """P2-2: reject path traversal in the per_agent_template relative
    path. Manifest is ours but defense-in-depth matters — the fix is
    trivial and prevents a future pack author from shipping a bad
    manifest that writes outside the package tree."""
    from app.services.template_engine import TemplateEngine
    with pytest.raises(ValueError, match="'..' segments"):
        TemplateEngine._per_agent_out_path("../../etc/passwd.py", "agent")
