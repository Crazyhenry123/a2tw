"""Unit tests for a2tw_runtime.skills.md_loader."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SDK_ROOT = Path(__file__).resolve().parents[1]
if str(SDK_ROOT) not in sys.path:
    sys.path.insert(0, str(SDK_ROOT))

from a2tw_runtime.skills.md_loader import (  # noqa: E402
    DuplicateSkillError,
    load_md_skills,
)


def _tool_name(tool):
    """Extract the tool's registered name across Strands / passthrough.

    Strands decorates with ``tool_name`` on a DecoratedFunctionTool;
    the test passthrough attaches ``_tool_name`` on the plain callable.
    """
    return getattr(tool, "tool_name", None) or getattr(tool, "_tool_name", None)


def _tool_description(tool):
    spec = getattr(tool, "tool_spec", None)
    if spec:
        return spec.get("description", "")
    return getattr(tool, "_tool_description", "")


def _invoke(tool):
    """Call the tool and return its stringified output, normalizing
    over Strands' ``ToolResult`` vs the passthrough's bare return."""
    if hasattr(tool, "invoke"):
        result = tool.invoke({})
        if hasattr(result, "content"):
            return str(result.content)
        return str(result)
    return tool()


SKILL_BODY_PPTX = """\
---
name: pptx
description: Builds PowerPoint decks from structured outlines.
---
# PPTX Skill

Use this when the user asks to create a slide deck.
"""

SKILL_BODY_DOCX = """\
---
name: docx
description: Generates Microsoft Word documents from templated data.
---
# DOCX Skill

Create a Word doc from the user's input.
"""

SKILL_BODY_MALFORMED = """\
---
name: 1-invalid-name
description: This has an invalid name starting with digit.
---
body
"""


def _write_skill(root: Path, slug: str, body: str) -> Path:
    d = root / slug
    d.mkdir(parents=True, exist_ok=True)
    p = d / "SKILL.md"
    p.write_text(body, encoding="utf-8")
    return p


def test_missing_dir_returns_empty_list(tmp_path: Path):
    tools = load_md_skills(tmp_path / "does_not_exist")
    assert tools == []


def test_empty_dir_returns_empty_list(tmp_path: Path):
    (tmp_path / "skills").mkdir()
    tools = load_md_skills(tmp_path / "skills")
    assert tools == []


def test_single_skill_loaded(tmp_path: Path):
    _write_skill(tmp_path, "pptx_id", SKILL_BODY_PPTX)
    tools = load_md_skills(tmp_path)
    assert len(tools) == 1
    tool = tools[0]
    assert _tool_name(tool) == "use_pptx"
    assert "PowerPoint" in _tool_description(tool)


def test_multiple_skills_loaded_sorted(tmp_path: Path):
    _write_skill(tmp_path, "b_pptx", SKILL_BODY_PPTX)
    _write_skill(tmp_path, "a_docx", SKILL_BODY_DOCX)
    tools = load_md_skills(tmp_path)
    assert len(tools) == 2
    # Sorted by path → a_docx first.
    assert tools[0]._tool_name == "use_docx"
    assert tools[1]._tool_name == "use_pptx"


def test_tool_invocation_returns_full_body(tmp_path: Path):
    _write_skill(tmp_path, "pptx_id", SKILL_BODY_PPTX)
    tools = load_md_skills(tmp_path)
    result = _invoke(tools[0])
    assert "# PPTX Skill" in result
    assert "slide deck" in result
    # Frontmatter is part of the returned body — the model sees what's
    # on disk, including the yaml header. That's intentional: the
    # frontmatter content (name, description) is useful context.
    assert "---\nname: pptx" in result


def test_malformed_frontmatter_skipped_not_fatal(tmp_path: Path, caplog):
    """A single corrupt SKILL.md must not brick boot for the
    surrounding valid ones."""
    _write_skill(tmp_path, "good_id", SKILL_BODY_PPTX)
    _write_skill(tmp_path, "bad_id", SKILL_BODY_MALFORMED)
    tools = load_md_skills(tmp_path)
    assert len(tools) == 1
    assert tools[0]._tool_name == "use_pptx"
    # Should have logged a warning about the bad one.
    assert any(
        "bad_id" in r.message and "Skipping" in r.message
        for r in caplog.records
    ), f"Expected skip-warning for bad_id, got: {[r.message for r in caplog.records]}"


def test_duplicate_tool_name_raises(tmp_path: Path):
    """Two SKILL.md files declaring the same `name` collide in the
    model's tool catalog. Fail fast."""
    _write_skill(tmp_path, "first_id", SKILL_BODY_PPTX)
    _write_skill(tmp_path, "second_id", SKILL_BODY_PPTX)
    with pytest.raises(DuplicateSkillError, match="use_pptx"):
        load_md_skills(tmp_path)


def test_skill_body_read_on_every_invocation(tmp_path: Path):
    """Long-lived agent: package rebuild updates on-disk SKILL.md;
    next tool call picks up the new body. No restart needed."""
    md_path = _write_skill(tmp_path, "pptx_id", SKILL_BODY_PPTX)
    tools = load_md_skills(tmp_path)

    original = _invoke(tools[0])
    assert "slide deck" in original

    # Rewrite while the tool is still bound.
    updated = SKILL_BODY_PPTX.replace(
        "Use this when the user asks to create a slide deck.",
        "Updated: use this to build presentations.",
    )
    md_path.write_text(updated, encoding="utf-8")

    fresh = _invoke(tools[0])
    assert "Updated: use this" in fresh
    assert "slide deck" not in fresh


def test_file_read_error_returns_error_string(tmp_path: Path):
    """If the file disappears between load and invoke, the tool
    returns an error marker instead of raising — keeps the agent
    usable for other skills."""
    md_path = _write_skill(tmp_path, "pptx_id", SKILL_BODY_PPTX)
    tools = load_md_skills(tmp_path)
    md_path.unlink()
    result = _invoke(tools[0])
    assert result.startswith("ERROR:")
    assert "pptx" in result
