"""Unit tests for the pure-logic catalog_pins loader in a2tw_common."""

from pathlib import Path

import pytest

from a2tw_common.clients.catalog_pins import load_pins


@pytest.fixture
def pins_file(tmp_path: Path):
    p = tmp_path / "pins.yaml"

    def _write(body: str) -> Path:
        p.write_text(body)
        return p

    return _write


class TestLoadPins:
    def test_roundtrip(self, pins_file):
        path = pins_file(
            """
version: 1
mcp:
  pins:
    - { source: awslabs_mcp, name: lambda-mcp-server }
    - { source: official,    name: io.github.github/github-mcp-server }
  exclusions:
    - { source: npm, name: "@dead/pkg" }
skills:
  pins: []
  exclusions: []
"""
        )
        pins, excl = load_pins(path, "mcp")
        assert ("awslabs_mcp", "lambda-mcp-server") in pins
        assert ("official", "io.github.github/github-mcp-server") in pins
        assert ("npm", "@dead/pkg") in excl

    def test_missing_file_returns_empty(self, tmp_path):
        pins, excl = load_pins(tmp_path / "nope.yaml", "mcp")
        assert pins == set()
        assert excl == set()

    def test_malformed_yaml_returns_empty(self, pins_file):
        path = pins_file("::: not yaml :::")
        pins, excl = load_pins(path, "mcp")
        assert pins == set()
        assert excl == set()

    def test_wrong_section_returns_empty(self, pins_file):
        path = pins_file(
            """
mcp:
  pins:
    - { source: awslabs_mcp, name: x }
"""
        )
        pins, excl = load_pins(path, "skills")
        assert pins == set()
        assert excl == set()

    def test_name_lowercased_for_key(self, pins_file):
        path = pins_file(
            """
mcp:
  pins:
    - { source: official, name: Some-MixedCase-Name }
"""
        )
        pins, _ = load_pins(path, "mcp")
        assert ("official", "some-mixedcase-name") in pins

    def test_pins_as_dict_does_not_crash(self, pins_file):
        # Schema-drift defense: if someone writes `pins:` as a mapping by
        # mistake, return empty sets with a warning instead of AttributeError.
        path = pins_file(
            """
mcp:
  pins:
    source: official
    name: foo
"""
        )
        pins, excl = load_pins(path, "mcp")
        assert pins == set()
        assert excl == set()

    def test_entry_is_not_dict_skipped(self, pins_file):
        path = pins_file(
            """
mcp:
  pins:
    - just-a-string
    - { source: official, name: real-pin }
"""
        )
        pins, _ = load_pins(path, "mcp")
        assert pins == {("official", "real-pin")}

    def test_top_level_not_mapping_returns_empty(self, pins_file):
        path = pins_file("- not\n- a mapping")
        pins, excl = load_pins(path, "mcp")
        assert pins == set()
        assert excl == set()
