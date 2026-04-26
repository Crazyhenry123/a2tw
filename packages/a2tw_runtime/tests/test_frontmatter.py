"""Unit tests for a2tw_runtime.skills.frontmatter."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

SDK_ROOT = Path(__file__).resolve().parents[1]
if str(SDK_ROOT) not in sys.path:
    sys.path.insert(0, str(SDK_ROOT))

from a2tw_runtime.skills.frontmatter import (  # noqa: E402
    FrontmatterError,
    SkillFrontmatter,
    parse_frontmatter,
)


VALID = """\
---
name: pptx
description: Builds PowerPoint decks from structured outlines.
---
# PPTX Skill

Use this when the user asks to create a slide deck.
"""


def test_valid_parses_cleanly():
    fm = parse_frontmatter(VALID)
    assert fm.name == "pptx"
    assert fm.description.startswith("Builds PowerPoint")
    assert fm.tool_name == "use_pptx"
    assert fm.body.startswith("# PPTX Skill")


def test_body_preserved_verbatim():
    """Body content (after closing ---) returned unmodified modulo a
    single leading-blank-line trim — authors often leave one."""
    src = """\
---
name: a
description: Twenty chars minimum please kthx.
---

Body line 1
Body line 2
"""
    fm = parse_frontmatter(src)
    assert fm.body == "Body line 1\nBody line 2\n"


def test_missing_opening_delimiter():
    with pytest.raises(FrontmatterError, match="must start with '---'"):
        parse_frontmatter("name: foo\n---\nbody")


def test_missing_closing_delimiter():
    with pytest.raises(FrontmatterError, match="no closing"):
        parse_frontmatter("---\nname: x\ndescription: no closer here lol\n")


def test_missing_name():
    src = "---\ndescription: Long enough description here thanks.\n---\nbody"
    with pytest.raises(FrontmatterError, match="missing required 'name'"):
        parse_frontmatter(src)


def test_missing_description():
    src = "---\nname: x\n---\nbody"
    with pytest.raises(FrontmatterError, match="missing required 'description'"):
        parse_frontmatter(src)


def test_description_too_short():
    src = "---\nname: x\ndescription: too short\n---\n"
    with pytest.raises(FrontmatterError, match="too short"):
        parse_frontmatter(src)


def test_invalid_name_with_hyphen():
    src = (
        "---\n"
        "name: has-a-hyphen\n"
        "description: Twenty chars minimum description here.\n"
        "---\n"
    )
    with pytest.raises(FrontmatterError, match="must be a Python identifier"):
        parse_frontmatter(src)


def test_invalid_name_starts_with_digit():
    src = (
        "---\n"
        "name: 1leading\n"
        "description: Twenty chars minimum description here.\n"
        "---\n"
    )
    with pytest.raises(FrontmatterError, match="must be a Python identifier"):
        parse_frontmatter(src)


def test_unknown_key_rejected():
    """Typos must fail loudly — silent drop is how we lost dept data
    in the slug-skill era."""
    src = (
        "---\n"
        "name: x\n"
        "description: Twenty chars minimum description here.\n"
        "categroy: typo_here\n"  # intentional typo
        "---\n"
    )
    with pytest.raises(FrontmatterError, match="Unknown frontmatter key"):
        parse_frontmatter(src)


def test_quoted_values_are_unquoted():
    src = (
        '---\n'
        'name: quoted\n'
        'description: "Twenty chars minimum description here."\n'
        '---\n'
        'body\n'
    )
    fm = parse_frontmatter(src)
    assert fm.description == "Twenty chars minimum description here."


def test_tool_name_has_use_prefix():
    """Prefix is part of the SDK contract; generated templates depend
    on it to namespace against gateway tools."""
    fm = SkillFrontmatter(
        name="market_intel",
        description="x" * 30,
        body="",
    )
    assert fm.tool_name == "use_market_intel"
