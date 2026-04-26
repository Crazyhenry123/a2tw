"""Jinja2 template engine for the Strands package pack.

Loads a versioned pack (e.g. ``strands/v1``) from
``services/deployment/app/templates/<pack_id>/`` and renders it against
a RenderContext.

Design invariants
-----------------

1. **StrictUndefined.** A template referencing a field not on
   ``RenderContext`` raises ``jinja2.UndefinedError`` at render time.
   No silent empty strings, no hidden typos.

2. **No runtime I/O from templates.** We preload all ``.j2`` files at
   engine construction. Templates can't use ``{% include %}`` against
   the filesystem at render time — the environment uses a
   ``DictLoader`` backed by the preloaded snapshot.

3. **One RenderContext per pack.** The context dataclass fields ARE
   the template surface. Changing templates means touching the context.

4. **Deterministic output.** Given the same context, render_pack
   returns byte-identical bytes across calls. No clocks, no env reads,
   no random values — all variance must come from the context.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import jinja2

from app.services.render_context import RenderContext

logger = logging.getLogger(__name__)


# Location of the template packs. Each pack is a directory of .j2
# files + a template_manifest.json with the pack id and file list.
TEMPLATES_ROOT = Path(__file__).resolve().parent.parent / "templates"


@dataclass(frozen=True)
class TemplatePack:
    """One versioned set of Jinja templates.

    ``files`` maps relative output paths (e.g. ``"src/entry_point.py"``)
    to Jinja template source. The key intentionally omits the ``.j2``
    suffix — the rendered file drops it.
    """

    pack_id: str                       # e.g. "strands/v1"
    files: dict[str, str]              # output_path -> template source
    manifest: dict[str, Any]           # the pack's template_manifest.json


class TemplateEngine:
    """Loads + caches template packs and renders them against a RenderContext."""

    def __init__(self, packs_root: Path = TEMPLATES_ROOT):
        self._root = packs_root
        self._packs: dict[str, TemplatePack] = {}
        self._envs: dict[str, jinja2.Environment] = {}

    def load_pack(self, pack_id: str) -> TemplatePack:
        """Load a pack from disk on first use; cache thereafter."""
        if pack_id in self._packs:
            return self._packs[pack_id]

        pack_dir = self._root / pack_id
        if not pack_dir.is_dir():
            raise FileNotFoundError(
                f"Template pack {pack_id!r} not found at {pack_dir}"
            )

        manifest_path = pack_dir / "template_manifest.json"
        if not manifest_path.is_file():
            raise FileNotFoundError(
                f"Template pack {pack_id!r} missing template_manifest.json"
            )
        manifest = json.loads(manifest_path.read_text())

        files: dict[str, str] = {}
        for tmpl in pack_dir.rglob("*.j2"):
            rel = tmpl.relative_to(pack_dir)
            out_path = str(rel.with_suffix("")) if rel.suffix == ".j2" else str(rel)
            files[out_path] = tmpl.read_text()

        pack = TemplatePack(pack_id=pack_id, files=files, manifest=manifest)
        self._packs[pack_id] = pack
        self._envs[pack_id] = self._build_env(pack)
        return pack

    def render_pack(
        self, pack_id: str, context: RenderContext,
    ) -> dict[str, str]:
        """Render the pack against ``context``.

        Returns ``{output_path: rendered_str}``. Output paths are the
        pack-relative paths without the ``.j2`` suffix, matching what
        the package builder will write into the archive.

        Per-agent templates (the one declared in
        ``template_manifest.json:per_agent_template``) are rendered
        once per agent and expanded into per-agent output paths — e.g.
        the pack ships ``src/agents/agent.py`` once, but we emit
        ``src/agents/<safe_name>.py`` for each binding.
        """
        pack = self.load_pack(pack_id)
        env = self._envs[pack_id]
        namespace = self._build_namespace(context)

        per_agent_tmpl = pack.manifest.get("per_agent_template")

        out: dict[str, str] = {}
        for rel_path in pack.files:
            if rel_path == per_agent_tmpl:
                # Expand once per agent. Each agent render sees a
                # namespace with its own AgentRenderCtx bound as
                # `agent` on top of the base namespace.
                for agent in context.agents:
                    per_ns = dict(namespace)
                    per_ns["agent"] = asdict(agent)
                    out_key = self._per_agent_out_path(
                        rel_path, agent.safe_name,
                    )
                    tmpl = env.get_template(rel_path)
                    out[out_key] = tmpl.render(**per_ns)
                continue

            tmpl = env.get_template(rel_path)
            out[rel_path] = tmpl.render(**namespace)
        return out

    @staticmethod
    def _per_agent_out_path(template_rel: str, safe_name: str) -> str:
        """Replace the final filename stem with the agent's safe_name.

        e.g. ``src/agents/agent.py`` + ``researcher`` → ``src/agents/researcher.py``.

        P2-2: reject ``..`` path segments. Template_rel comes from our
        own manifest, but defense-in-depth — a future pack author who
        drops a ``../`` in ``per_agent_template`` would otherwise write
        files outside the package build directory.
        """
        p = Path(template_rel)
        if ".." in p.parts:
            raise ValueError(
                f"per_agent_template path {template_rel!r} contains '..' segments"
            )
        parent = str(p.parent)
        suffix = p.suffix
        if parent in (".", ""):
            return f"{safe_name}{suffix}"
        return f"{parent}/{safe_name}{suffix}"

    # ── internals ─────────────────────────────────────────────────────

    @staticmethod
    def _build_env(pack: TemplatePack) -> jinja2.Environment:
        env = jinja2.Environment(
            loader=jinja2.DictLoader(pack.files),
            undefined=jinja2.StrictUndefined,
            autoescape=False,         # generating source code, not HTML
            keep_trailing_newline=True,
            trim_blocks=False,
            lstrip_blocks=False,
        )
        env.filters["tojson"] = lambda v: json.dumps(v, ensure_ascii=False)
        env.filters["escape_triple_quotes"] = _escape_triple_quotes
        # pystr: safe Python-string-literal quoting for any user-supplied
        # value that would otherwise close the string it's embedded in.
        # json.dumps emits a fully-quoted, escape-safe string literal
        # that happens to be valid Python syntax for the same value.
        # Templates use this INSTEAD of wrapping in literal quotes:
        #   BAD:  MODEL_ID = "{{ agent.model_id }}"
        #   GOOD: MODEL_ID = {{ agent.model_id | pystr }}
        #
        # P2-3: strict type check. If a dict/list reaches pystr we
        # would previously render str(dict) as a Python string literal
        # — valid syntax, semantically wrong. Raise TypeError so the
        # future bug surfaces at render time, not in prod.
        env.filters["pystr"] = _pystr
        return env

    @staticmethod
    def _build_namespace(context: RenderContext) -> dict[str, Any]:
        """Build the Jinja namespace.

        Convention: top-level fields of RenderContext become top-level
        names in the namespace. The full context is also bound as
        ``ctx`` for templates that want to introspect.

        Nested dataclasses (AgentRenderCtx) are converted to dicts so
        Jinja's attribute access works uniformly with ``{{ agent.name }}``.
        """
        d = asdict(context)
        # Remove the private escape hatch — templates must never read it.
        d.pop("_proposal_ref", None)
        d["ctx"] = d.copy()
        return d


def _escape_triple_quotes(value: str) -> str:
    """Escape triple quotes for embedding inside a triple-quoted Python string.

    ``\"\"\"`` inside a generated docstring would close it early. This
    keeps the rendered Python parseable even when a user-supplied
    system_prompt contains them.
    """
    if not isinstance(value, str):
        value = str(value)
    return value.replace('"""', r'\"\"\"').replace("'''", r"\'\'\'")


def _pystr(value: object) -> str:
    """Render ``value`` as a Python string literal via ``json.dumps``.

    Strict: refuses non-str inputs so a field-type regression (e.g.
    someone passes a dict to this filter) fails loudly rather than
    silently producing ``str(dict)`` in generated code.
    """
    if not isinstance(value, str):
        raise TypeError(
            f"pystr filter expects str, got {type(value).__name__}: {value!r}"
        )
    return json.dumps(value)
