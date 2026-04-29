"""Tests for a2tw_common.skill_frontmatter + sync with a2tw_runtime.

Phase 6: the control-plane validator (a2tw_common) and the runtime
loader (a2tw_runtime) are two copies of the same parser. Drift between
them is a silent correctness bug — a skill that passes authoring
validation but fails runtime load, or vice-versa, ends up in the
wrong bucket. These tests exercise both implementations against a
shared corpus and assert equivalent outputs.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Add both package roots so we can import a2tw_common + a2tw_runtime
# side by side without installing either.
REPO_ROOT = Path(__file__).resolve().parents[3]
for pkg in ("packages/a2tw_common", "packages/a2tw_runtime"):
    p = REPO_ROOT / pkg
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from a2tw_common.skill_frontmatter import (  # noqa: E402
    FrontmatterError,
    SkillFrontmatter,
    parse_frontmatter,
)
from a2tw_runtime.skills import frontmatter as runtime_fm  # noqa: E402


VALID = """\
---
name: pptx
description: Builds PowerPoint decks from structured outlines.
---
# PPTX Skill

Use this when the user asks to create a slide deck.
"""

VALID_QUOTED = """\
---
name: "web_search"
description: 'Search the web via the preferred search backend.'
---
Body goes here.
"""

INVALID_NO_OPEN = "name: pdf\ndescription: foo\n"

INVALID_NO_CLOSE = """\
---
name: pdf
description: foo bar baz quux with enough length
# no closing ---
"""

INVALID_SHORT_DESC = """\
---
name: x
description: too short
---
body
"""

INVALID_UNKNOWN_KEY = """\
---
name: x
description: A perfectly valid description string.
source: docs
---
body
"""

INVALID_BAD_NAME = """\
---
name: has-dashes
description: A perfectly valid description string.
---
body
"""


# ── Direct validator tests ──


def test_valid_parses_cleanly():
    fm = parse_frontmatter(VALID)
    assert fm.name == "pptx"
    assert fm.description.startswith("Builds PowerPoint")
    assert fm.tool_name == "use_pptx"
    assert fm.body.startswith("# PPTX Skill")


def test_valid_quoted_values():
    fm = parse_frontmatter(VALID_QUOTED)
    assert fm.name == "web_search"
    assert fm.description == "Search the web via the preferred search backend."


def test_body_returned_without_frontmatter():
    fm = parse_frontmatter(VALID)
    assert "---" not in fm.body.split("\n")[0]


def test_missing_opening_fence():
    with pytest.raises(FrontmatterError, match="start with '---'"):
        parse_frontmatter(INVALID_NO_OPEN)


def test_missing_closing_fence():
    with pytest.raises(FrontmatterError, match="no closing"):
        parse_frontmatter(INVALID_NO_CLOSE)


def test_description_too_short():
    with pytest.raises(FrontmatterError, match="too short"):
        parse_frontmatter(INVALID_SHORT_DESC)


def test_unknown_key_rejected():
    with pytest.raises(FrontmatterError, match="Unknown frontmatter key 'source'"):
        parse_frontmatter(INVALID_UNKNOWN_KEY)


def test_bad_name_rejected():
    with pytest.raises(FrontmatterError, match="must be a Python identifier"):
        parse_frontmatter(INVALID_BAD_NAME)


def test_name_rejected_when_missing():
    with pytest.raises(FrontmatterError, match="missing required 'name'"):
        parse_frontmatter(
            "---\n"
            "description: A description that is long enough to pass.\n"
            "---\n"
        )


def test_description_rejected_when_missing():
    with pytest.raises(FrontmatterError, match="missing required 'description'"):
        parse_frontmatter("---\nname: foo\n---\n")


# ── Cross-package sync: same input, same result ──


@pytest.mark.parametrize("src", [VALID, VALID_QUOTED])
def test_runtime_and_common_agree_on_valid(src):
    """Both parsers produce dataclasses with identical fields."""
    a = parse_frontmatter(src)
    b = runtime_fm.parse_frontmatter(src)
    assert a.name == b.name
    assert a.description == b.description
    assert a.body == b.body
    assert a.tool_name == b.tool_name


@pytest.mark.parametrize(
    "src",
    [
        INVALID_NO_OPEN,
        INVALID_NO_CLOSE,
        INVALID_SHORT_DESC,
        INVALID_UNKNOWN_KEY,
        INVALID_BAD_NAME,
    ],
)
def test_runtime_and_common_agree_on_invalid(src):
    """Both parsers raise on the same inputs. Don't compare error text —
    that's fragile; just assert parity of the accept/reject decision."""
    with pytest.raises(FrontmatterError):
        parse_frontmatter(src)
    with pytest.raises(runtime_fm.FrontmatterError):
        runtime_fm.parse_frontmatter(src)


def test_min_description_len_consistent():
    """Both packages ship the same minimum — regressions show up here
    rather than at the integration layer."""
    from a2tw_common.skill_frontmatter import MIN_DESCRIPTION_LEN as COMMON_MIN
    assert COMMON_MIN == runtime_fm.MIN_DESCRIPTION_LEN


def test_tool_name_prefix_consistent():
    """``use_<name>`` prefix is load-bearing for proposal-author
    prompts; guard it against silent renames."""
    a = parse_frontmatter(VALID)
    b = runtime_fm.parse_frontmatter(VALID)
    assert a.tool_name.startswith("use_")
    assert b.tool_name == a.tool_name
