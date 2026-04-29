"""SKILL.md frontmatter parser — shared across services.

Same grammar + validation rules as ``a2tw_runtime.skills.frontmatter``
so what passes validation at authoring time (this module, called from
core-domain's /skills routes) is exactly what will pass the runtime
loader at agent cold-start.

**Kept in sync manually.** Both copies exist because:
  * a2tw_runtime is shipped inside generated Bedrock Runtime containers
    and can't pull from the broader a2tw_common package (different
    deploy surface, different deps allowed).
  * a2tw_common is a Python workspace the control-plane services
    share.

When you change one, mirror the change to the other. A cross-module
test (``packages/a2tw_common/tests/test_frontmatter_sync.py``)
asserts the two implementations agree on a corpus of inputs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


_KEY_RE = re.compile(r"^[a-z_][a-z0-9_]*$")
_NAME_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,62}$")

# Keys the parser accepts. Anything else raises FrontmatterError to
# catch typos. Add intentional keys here; don't just let them slide.
_ALLOWED_KEYS = frozenset({"name", "description"})

MIN_DESCRIPTION_LEN = 20


class FrontmatterError(ValueError):
    """Malformed or insufficient frontmatter. Raised by parse_frontmatter
    at authoring time; surfaced to the UI as a 422 so the user can fix
    and retry immediately."""


@dataclass(frozen=True)
class SkillFrontmatter:
    name: str          # Python-identifier-safe, 1-63 chars
    description: str   # >= MIN_DESCRIPTION_LEN chars
    body: str          # everything after the closing ---

    @property
    def tool_name(self) -> str:
        """Tool name exposed to the model: ``use_<name>``."""
        return f"use_{self.name}"


def parse_frontmatter(text: str) -> SkillFrontmatter:
    """Parse a SKILL.md file's content. Raises FrontmatterError on failure.

    See module docstring for rules. The canonical implementation lives in
    ``a2tw_runtime.skills.frontmatter``; this one is kept synchronized.
    """
    if not text.startswith("---"):
        raise FrontmatterError(
            "SKILL.md must start with '---' on line 1 (no BOM, no "
            "leading blank line)"
        )

    lines = text.splitlines()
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
    if text.endswith("\n") and not body.endswith("\n"):
        body += "\n"
    return SkillFrontmatter(name=name, description=description, body=body)


def _unquote(value: str) -> str:
    """Strip balanced single or double quotes. No escape handling."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        return value[1:-1]
    return value
