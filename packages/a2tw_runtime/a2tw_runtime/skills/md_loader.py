"""Loads SKILL.md files from an on-disk skill directory and wraps each
as a Strands ``@tool`` the model can invoke.

Progressive disclosure pattern
------------------------------
At cold start we parse frontmatter only (tiny, ~200 bytes per skill)
to register each tool's ``name`` + ``description``. The model sees just
those. The full SKILL.md body is read from disk ONLY when the model
decides to invoke the tool, keeping the context window cheap.

Expected directory layout
-------------------------
The deployment service's package builder writes skills as:

    skills/
      <skill_id>/
        SKILL.md
        references/        (optional, read on demand)
        scripts/           (optional, executed via Code Interpreter)

We glob ``skills/*/SKILL.md`` — one tool per matched file.

Failure policy
--------------
* Missing dir → return ``[]``. (Empty deployments are valid.)
* A SKILL.md with bad frontmatter → log warning, SKIP that one,
  continue loading the rest. One corrupt skill must not brick the
  whole agent at boot.
* Duplicate tool name across skills → raise DuplicateSkillError. This
  would collide in the model's tool catalog and silently route the
  wrong call, so fail fast.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable

from a2tw_runtime.skills.frontmatter import (
    FrontmatterError,
    SkillFrontmatter,
    parse_frontmatter,
)

logger = logging.getLogger(__name__)


class DuplicateSkillError(RuntimeError):
    """Two SKILL.md files produced the same ``tool_name``."""


def load_md_skills(skills_dir: Path | str) -> list[Callable[..., Any]]:
    """Enumerate ``skills/*/SKILL.md`` and return a list of
    Strands-compatible tool callables.

    The actual wrapping uses ``strands.tool`` when available; if
    Strands is not importable (unit-test environment) we fall back to
    a decorator-free callable that still carries the right
    ``__name__`` and ``__doc__`` so the caller can inspect.

    Trust boundary (P3-5)
    ---------------------
    ``skills_dir`` is treated as trusted. The only intended caller is
    the generated ``entry_point.py`` which hard-codes a path relative
    to its own ``__file__``. If you ever expose this function as a
    public API where the argument is user-controllable, add a
    containment check (e.g. ``skills_dir.resolve().is_relative_to(
    package_root)``) before calling — ``Path.glob`` follows symlinks
    by default, so a crafted path can otherwise read arbitrary files.
    """
    root = Path(skills_dir)
    if not root.is_dir():
        logger.info("No skills dir at %s — loading zero MD skills", root)
        return []

    tool_decorator = _resolve_tool_decorator()

    tools: list[Callable[..., Any]] = []
    seen_names: set[str] = set()
    for md_path in sorted(root.glob("*/SKILL.md")):
        try:
            fm = parse_frontmatter(md_path.read_text(encoding="utf-8"))
        except FrontmatterError as e:
            logger.warning(
                "Skipping SKILL.md with bad frontmatter at %s: %s",
                md_path, e,
            )
            continue

        if fm.tool_name in seen_names:
            raise DuplicateSkillError(
                f"Tool name {fm.tool_name!r} is used by two skills. "
                "Rename one — Phase 1 resolver should prevent this but "
                "the runtime checks too, because duplicate tool names "
                "silently mis-route invocations."
            )
        seen_names.add(fm.tool_name)

        tools.append(_build_tool(fm, md_path, tool_decorator))

    logger.info("Loaded %d MD skills from %s", len(tools), root)
    return tools


def _build_tool(
    fm: SkillFrontmatter,
    md_path: Path,
    tool_decorator: Callable[..., Any],
) -> Callable[..., Any]:
    """Wrap one skill as a callable the model can invoke.

    Body is re-read on every call. A long-lived agent that gets
    updated skills (via package rebuild + ECS rollout) picks up the
    new body without a restart — the on-disk file is source of truth.
    """

    def _invoke() -> str:
        try:
            return md_path.read_text(encoding="utf-8")
        except OSError as e:
            # Don't leak FS paths to the model; just surface the fact
            # that the skill is unavailable.
            logger.exception("Failed to read %s", md_path)
            return f"ERROR: skill {fm.name!r} is unavailable ({e.__class__.__name__})"

    _invoke.__name__ = fm.tool_name
    _invoke.__doc__ = fm.description
    return tool_decorator(
        name=fm.tool_name,
        description=fm.description,
    )(_invoke)


def _resolve_tool_decorator() -> Callable[..., Any]:
    """Return ``strands.tool`` if available, else a passthrough decorator.

    The passthrough is for tests and for environments where Strands
    isn't installed — production containers always have Strands.
    """
    try:
        from strands import tool  # type: ignore[import-not-found]
        return tool
    except ImportError:
        logger.info(
            "strands not importable — using passthrough tool decorator "
            "(test environment?)"
        )

        def _passthrough(name: str, description: str):
            def _wrap(fn):
                fn._tool_name = name  # type: ignore[attr-defined]
                fn._tool_description = description  # type: ignore[attr-defined]
                return fn
            return _wrap

        return _passthrough
