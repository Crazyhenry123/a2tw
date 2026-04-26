"""Credential-service-local pin/exclusion loader.

Thin wrapper over a2tw_common.clients.catalog_pins that resolves the YAML
path (defaults to the co-located catalog_pins.yaml; overridable via
A2TW_CATALOG_PINS_PATH).
"""

from __future__ import annotations

import os
from pathlib import Path

from a2tw_common.clients.catalog_pins import load_pins as _load_pins

_DEFAULT_PATH = Path(__file__).with_name("catalog_pins.yaml")


def _resolve_path() -> Path:
    override = os.environ.get("A2TW_CATALOG_PINS_PATH", "").strip()
    return Path(override) if override else _DEFAULT_PATH


def load_pins(
    resource_type: str,
) -> tuple[set[tuple[str, str]], set[tuple[str, str]]]:
    return _load_pins(_resolve_path(), resource_type)
