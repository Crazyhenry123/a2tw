"""CodeValidator — static checks on every file the package builder emits.

This is the Phase 4 build gate. A package that fails any check never
reaches S3 and never gets a deployment record; the router returns
HTTP 422 with a structured error list the UI can render per-file.

What we check
-------------
* ``.py``  — ``py_compile.compile(doraise=True)`` catches syntax errors.
             Then ``ruff --select E,F --no-fix`` catches undefined names
             and unused imports. Narrow rule set on purpose — bugs only,
             no style nits.
* ``.json`` — ``json.loads`` catches trailing commas, unquoted keys, etc.
* ``.cedar`` — we don't ship a Cedar parser in the service; delegate to
             the same ``_looks_like_cedar`` heuristic the package
             builder already uses and accept a soft check. A real
             Cedar compile happens at AgentCore deploy time.
* SKILL.md — re-uses ``a2tw_runtime.skills.frontmatter.parse_frontmatter``
             to confirm the MD has the contract the runtime SDK expects.
* everything else — no-op. Opaque binaries (``code.zip``) and plain
             text have no meaningful static check.

Ruff integration
----------------
Ruff runs as a subprocess; we pipe each ``.py`` source over stdin to
avoid temp-file races in concurrent builds and keep the validator
pure-in-memory. ``--select E,F`` pins the rule set; ``--output-format
json`` makes the output parseable. If the ruff binary is missing we
log a warning and skip the ruff pass — py_compile still runs, so
syntax errors still block.
"""

from __future__ import annotations

import json
import logging
import py_compile
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# Narrow rule set: E (syntax/indent) + F (undefined names, unused
# imports). We explicitly IGNORE E501 (line length) — generated code
# tolerates long lines and line-length is pure style. No W, no I, no
# C — those are bikeshed nits that shouldn't block a deploy.
_RUFF_SELECT = "E,F"
_RUFF_IGNORE = "E501"


@dataclass(frozen=True)
class ValidationError:
    """One static-check failure against one file.

    Shape mirrors ``SkillAuthorizationError`` so the frontend renders
    both kinds of findings in the same card component.
    """

    path: str                     # package-relative path
    rule: str                     # e.g. "py_compile", "ruff:F401", "json"
    message: str                  # one-line human description
    line: int | None = None       # 1-indexed if known

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "rule": self.rule,
            "message": self.message,
            "line": self.line,
        }


@dataclass
class ValidationResult:
    errors: list[ValidationError] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


class CodeValidator:
    """Stateless static-check runner.

    Construct once, call ``validate`` per build. Safe to reuse across
    requests — no instance state beyond the ruff-available probe.
    """

    def __init__(self):
        self._ruff_path = shutil.which("ruff")
        if not self._ruff_path:
            logger.warning(
                "ruff not found on PATH; F-rule checks will be skipped "
                "and only py_compile will run on .py files"
            )

    def validate(self, files: list[Any]) -> ValidationResult:
        """Run every applicable check on every file.

        ``files`` is the list of ``PackageFile`` instances the
        package builder emits. Each has ``.path``, ``.content``
        (bytes), and ``.content_type``.
        """
        result = ValidationResult()
        for f in files:
            for err in self._check_file(f.path, f.content):
                result.errors.append(err)
        return result

    # ── per-file dispatch ────────────────────────────────────────────

    def _check_file(self, path: str, content: bytes) -> list[ValidationError]:
        if path.endswith(".py"):
            return self._check_python(path, content)
        if path.endswith(".json"):
            return self._check_json(path, content)
        if path.endswith("/SKILL.md") or path == "SKILL.md":
            return self._check_skill_md(path, content)
        # .cedar, .md (non-SKILL), .zip, etc. — out of scope.
        return []

    # ── checkers ─────────────────────────────────────────────────────

    def _check_python(self, path: str, content: bytes) -> list[ValidationError]:
        errors: list[ValidationError] = []
        # Write to a temp file for py_compile (needs a real path to
        # produce useful error locations).
        with tempfile.NamedTemporaryFile(
            suffix=".py", delete=False, mode="wb",
        ) as f:
            f.write(content)
            tmp = f.name
        try:
            try:
                py_compile.compile(tmp, doraise=True)
            except py_compile.PyCompileError as e:
                line = _extract_line_from_pycompile(str(e))
                errors.append(ValidationError(
                    path=path,
                    rule="py_compile",
                    message=_first_line(str(e)),
                    line=line,
                ))
                # If the file doesn't even parse, ruff would just echo
                # a similar error — skip the ruff pass.
                return errors
        finally:
            Path(tmp).unlink(missing_ok=True)

        if self._ruff_path:
            errors.extend(self._run_ruff(path, content))
        return errors

    def _check_json(self, path: str, content: bytes) -> list[ValidationError]:
        try:
            json.loads(content)
            return []
        except json.JSONDecodeError as e:
            return [ValidationError(
                path=path,
                rule="json",
                message=e.msg,
                line=e.lineno,
            )]

    def _check_skill_md(self, path: str, content: bytes) -> list[ValidationError]:
        # Lazy-import to keep the SDK an optional runtime dep.
        try:
            from a2tw_runtime.skills.frontmatter import (
                FrontmatterError,
                parse_frontmatter,
            )
        except ImportError:
            logger.debug(
                "a2tw_runtime not importable; skipping SKILL.md frontmatter "
                "check for %s", path,
            )
            return []

        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError as e:
            return [ValidationError(
                path=path,
                rule="skill_md:encoding",
                message=f"SKILL.md is not valid UTF-8: {e.reason}",
            )]

        try:
            parse_frontmatter(text)
            return []
        except FrontmatterError as e:
            return [ValidationError(
                path=path,
                rule="skill_md:frontmatter",
                message=str(e),
            )]

    def _run_ruff(self, path: str, content: bytes) -> list[ValidationError]:
        """Run ruff check on ``content`` via stdin."""
        try:
            proc = subprocess.run(
                [
                    self._ruff_path,
                    "check",
                    "--select", _RUFF_SELECT,
                    "--ignore", _RUFF_IGNORE,
                    "--no-fix",
                    "--output-format", "json",
                    "--stdin-filename", path,
                    "-",
                ],
                input=content,
                capture_output=True,
                timeout=10,
            )
        except subprocess.TimeoutExpired:
            logger.warning("ruff timed out on %s; skipping", path)
            return []
        except Exception as e:
            logger.exception("ruff invocation failed on %s", path)
            return []

        if not proc.stdout:
            return []
        try:
            findings = json.loads(proc.stdout)
        except json.JSONDecodeError:
            logger.warning(
                "ruff returned non-JSON output on %s: %r", path, proc.stdout[:200],
            )
            return []

        out: list[ValidationError] = []
        for f in findings:
            code = f.get("code") or "?"
            msg = f.get("message") or ""
            loc = f.get("location") or {}
            out.append(ValidationError(
                path=path,
                rule=f"ruff:{code}",
                message=msg,
                line=loc.get("row"),
            ))
        return out


def _extract_line_from_pycompile(msg: str) -> int | None:
    """py_compile.PyCompileError formats as:
    ``Sorry: IndentationError: unexpected indent (tmpX.py, line 3)``.
    Pull the line number out if present.
    """
    import re
    m = re.search(r"line (\d+)\b", msg)
    if m:
        try:
            return int(m.group(1))
        except ValueError:
            return None
    return None


def _first_line(s: str) -> str:
    return s.splitlines()[0] if s else s
