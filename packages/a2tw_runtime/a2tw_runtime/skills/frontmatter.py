"""Claude-style SKILL.md frontmatter parser — minimal, no YAML dep.

Supported format (a subset of YAML):

    ---
    name: skill_slug
    description: A one-sentence description.
    ---
    # Body starts here

Rules
-----
* Must start with ``---`` on line 1.
* Ends at the first ``---`` alone on a line after line 1.
* Keys: ``[a-z_][a-z0-9_]*``. We explicitly reject unknown keys —
  typos in frontmatter should fail loudly, not silently.
* Values are single-line strings; multi-line folding is not supported.
* ``name`` must be a valid Python identifier (safe for tool names).
* ``description`` must be at least 20 characters — short descriptions
  are the #1 reason models fail to invoke a skill when it's relevant.

The last rule is enforced here because the Phase 1 authorization gate
already accepts skills without frontmatter (for backwards compat), so
this loader is the only runtime line of defence against weak metadata.

Why a hand-rolled parser?
-------------------------
PyYAML pulls in a C extension and ~1MB of runtime. The SDK ships
inside generated container images; keeping the dependency list tiny
matters for cold-start time and security surface. We only need a
narrow subset of YAML, so we just implement it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


_KEY_RE = re.compile(r"^[a-z_][a-z0-9_]*$")
_NAME_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,62}$")

# Keys the parser accepts. Anything else raises FrontmatterError to
# catch typos. Add intentional keys here; don't just let them slide.
_ALLOWED_KEYS = frozenset({"name", "description"})

MIN_DESCRIPTION_LEN = 20


class FrontmatterError(ValueError):
    """Malformed or insufficient frontmatter. The runtime SKIPS the
    skill with a loud warning rather than crashing the whole agent —
    but the repair persona should pick these up on the next scan."""


@dataclass(frozen=True)
class SkillFrontmatter:
    name: str                   # Python-identifier-safe
    description: str            # >= MIN_DESCRIPTION_LEN chars
    body: str                   # everything after the closing ---

    @property
    def tool_name(self) -> str:
        """Tool name exposed to the model: ``use_<name>``.

        Prefix makes the intent obvious in tool-choice prompts ("use
        the pptx skill") vs raw names which the model may not realise
        are callable.
        """
        return f"use_{self.name}"


def parse_frontmatter(text: str) -> SkillFrontmatter:
    """Parse a SKILL.md file's content. Raises FrontmatterError on failure."""
    if not text.startswith("---"):
        raise FrontmatterError(
            "SKILL.md must start with '---' on line 1 (no BOM, no leading blank line)"
        )

    lines = text.splitlines()
    # First '---' is line 0; find the closing marker.
    close_idx: int | None = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            close_idx = i
            break
    if close_idx is None:
        raise FrontmatterError("SKILL.md frontmatter has no closing '---'")

    fields: dict[str, str] = {}
    for raw in lines[1:close_idx]:
        line = raw.rstrip()
        if not line.strip():
            continue
        if ":" not in line:
            raise FrontmatterError(
                f"Frontmatter line is not 'key: value' form: {line!r}"
            )
        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip()
        if not _KEY_RE.match(key):
            raise FrontmatterError(
                f"Invalid frontmatter key {key!r}: must match [a-z_][a-z0-9_]*"
            )
        if key not in _ALLOWED_KEYS:
            raise FrontmatterError(
                f"Unknown frontmatter key {key!r}. Allowed: "
                f"{sorted(_ALLOWED_KEYS)}"
            )
        fields[key] = _unquote(value)

    name = fields.get("name")
    description = fields.get("description")

    if not name:
        raise FrontmatterError("Frontmatter missing required 'name'")
    if not _NAME_RE.match(name):
        raise FrontmatterError(
            f"Frontmatter name {name!r} must be a Python identifier "
            "(1–63 chars, letters/digits/underscore, must start with "
            "letter or underscore)"
        )

    if not description:
        raise FrontmatterError("Frontmatter missing required 'description'")
    if len(description) < MIN_DESCRIPTION_LEN:
        raise FrontmatterError(
            f"Frontmatter description too short ({len(description)} chars). "
            f"Must be at least {MIN_DESCRIPTION_LEN} chars — short "
            "descriptions are the top reason models skip a relevant skill."
        )

    body = "\n".join(lines[close_idx + 1:]).lstrip("\n")
    # splitlines drops the trailing newline; preserve it so re-serializing
    # the body byte-for-byte doesn't surprise callers who check file equality.
    if text.endswith("\n") and not body.endswith("\n"):
        body += "\n"
    return SkillFrontmatter(name=name, description=description, body=body)


def _unquote(value: str) -> str:
    """Strip balanced single or double quotes. No escape handling —
    authors who need quoted characters should use an unquoted value."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        return value[1:-1]
    return value
