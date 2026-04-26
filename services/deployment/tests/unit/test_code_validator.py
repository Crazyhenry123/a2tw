"""Unit tests for CodeValidator (Phase 4 build gate).

One test per file-type dispatch + error path. The validator runs
inside the build pipeline so a failure is the mechanism that stops
an invalid package from reaching S3.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

SERVICE_ROOT = Path(__file__).resolve().parents[2]
if str(SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(SERVICE_ROOT))

# Make a2tw_runtime importable so SKILL.md frontmatter checks work.
SDK_PATH = (
    SERVICE_ROOT.parent.parent / "packages" / "a2tw_runtime"
)
if SDK_PATH.exists() and str(SDK_PATH) not in sys.path:
    sys.path.insert(0, str(SDK_PATH))

from app.services.code_validator import (  # noqa: E402
    CodeValidator,
    ValidationError,
)


@dataclass
class _FakeFile:
    """Minimal stand-in for PackageFile."""
    path: str
    content: bytes


def _files(*pairs: tuple[str, bytes | str]) -> list[_FakeFile]:
    return [
        _FakeFile(
            path=p,
            content=(c.encode("utf-8") if isinstance(c, str) else c),
        )
        for p, c in pairs
    ]


# ── Python: valid + invalid ─────────────────────────────────────────


def test_valid_python_passes():
    v = CodeValidator()
    r = v.validate(_files(("src/ok.py", "x = 1\nprint(x)\n")))
    assert r.ok, r.errors


def test_syntax_error_surfaces_with_line():
    v = CodeValidator()
    r = v.validate(_files(
        ("src/bad.py", "def broken(\n  missing: colon\n"),
    ))
    assert not r.ok
    err = r.errors[0]
    assert err.path == "src/bad.py"
    assert err.rule == "py_compile"
    assert err.line is not None and err.line > 0


def test_indentation_error_surfaces():
    """Regression guard for the pre-Phase-2 multi-agent f-string bug
    that emitted invalid Python. If that ever re-surfaces, this gate
    must catch it before S3."""
    v = CodeValidator()
    r = v.validate(_files(
        ("src/entry_point.py",
         '"""doc"""\n    import logging\nlogger = logging.getLogger(__name__)\n'),
    ))
    assert not r.ok
    assert any(e.rule == "py_compile" for e in r.errors)


def test_ruff_catches_undefined_name():
    """F821 — reference to an undefined name. Syntax-valid but
    run-time broken. Without ruff this slips through py_compile."""
    v = CodeValidator()
    if v._ruff_path is None:
        pytest.skip("ruff binary not installed in this env")
    r = v.validate(_files(
        ("src/mod.py", "def f():\n    return nonexistent_name\n"),
    ))
    assert not r.ok
    assert any(
        e.rule.startswith("ruff:") and "F" in e.rule for e in r.errors
    ), r.errors


def test_ruff_catches_unused_import():
    """F401 — a typical silent-bug for generated code where a
    template kept an import after its user was removed."""
    v = CodeValidator()
    if v._ruff_path is None:
        pytest.skip("ruff binary not installed in this env")
    r = v.validate(_files(("src/mod.py", "import os  # not used\n")))
    assert not r.ok
    assert any(e.rule == "ruff:F401" for e in r.errors)


# ── JSON ────────────────────────────────────────────────────────────


def test_valid_json_passes():
    v = CodeValidator()
    r = v.validate(_files(("configs/runtime.json", '{"a": 1, "b": [1,2]}')))
    assert r.ok


def test_malformed_json_fails():
    v = CodeValidator()
    r = v.validate(_files(("configs/runtime.json", '{"a": 1,}')))
    assert not r.ok
    assert r.errors[0].rule == "json"


# ── SKILL.md ────────────────────────────────────────────────────────


def test_skill_md_valid_frontmatter_passes():
    body = (
        "---\n"
        "name: pptx\n"
        "description: Builds PowerPoint decks from structured outlines.\n"
        "---\n# PPTX\n"
    )
    v = CodeValidator()
    r = v.validate(_files(("artifacts/skills/abc/SKILL.md", body)))
    assert r.ok, r.errors


def test_skill_md_missing_frontmatter_fails():
    v = CodeValidator()
    r = v.validate(_files(
        ("artifacts/skills/abc/SKILL.md", "# just markdown, no frontmatter\n"),
    ))
    assert not r.ok
    assert r.errors[0].rule == "skill_md:frontmatter"


def test_skill_md_non_utf8_fails():
    v = CodeValidator()
    r = v.validate(_files(
        ("artifacts/skills/abc/SKILL.md", b"\xff\xfe not utf8"),
    ))
    assert not r.ok
    assert r.errors[0].rule == "skill_md:encoding"


# ── Binary / opaque files are no-ops ────────────────────────────────


def test_zip_file_is_not_checked():
    """code.zip is opaque bytes; validator must not attempt to parse
    it (would surface spurious errors)."""
    v = CodeValidator()
    r = v.validate(_files(("artifacts/skills/abc/code.zip", b"PK\x03\x04binary")))
    assert r.ok


def test_plain_md_not_skill_md_is_not_checked():
    """docs/architecture.md has no frontmatter contract; leave it alone."""
    v = CodeValidator()
    r = v.validate(_files(("docs/architecture.md", "# architecture\n")))
    assert r.ok


def test_cedar_file_no_op():
    """Cedar validation is deferred to AgentCore deploy-time; the
    validator doesn't try to parse it."""
    v = CodeValidator()
    r = v.validate(_files(("configs/policy.cedar",
                           "permit(principal, action, resource);")))
    assert r.ok


# ── Mixed batch: one good, one bad ──────────────────────────────────


def test_mixed_batch_returns_errors_for_bad_files_only():
    v = CodeValidator()
    r = v.validate(_files(
        ("src/ok.py", "x = 1\n"),
        ("configs/runtime.json", '{"a": 1}'),
        ("configs/broken.json", '{"oops"}'),
        ("src/also_ok.py", "y = 2\n"),
    ))
    assert not r.ok
    assert len(r.errors) == 1
    assert r.errors[0].path == "configs/broken.json"


# ── to_dict surface ─────────────────────────────────────────────────


def test_error_to_dict_includes_all_fields():
    err = ValidationError(
        path="src/x.py", rule="py_compile", message="bad", line=3,
    )
    d = err.to_dict()
    assert d == {
        "path": "src/x.py",
        "rule": "py_compile",
        "message": "bad",
        "line": 3,
    }
