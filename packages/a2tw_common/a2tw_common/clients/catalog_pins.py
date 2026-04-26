"""Load pin + exclusion config from a catalog_pins.yaml file.

Pure-logic reader — service layer tells it which path to read.  Missing file
returns empty sets (not an error); malformed YAML returns empty sets with a
warning.
"""

from __future__ import annotations

import logging
from pathlib import Path

import yaml

from a2tw_common.clients.catalog_tiers import pins_to_set

logger = logging.getLogger(__name__)


def _coerce_list(val: object, path: Path, key: str) -> list:
    if val is None:
        return []
    if isinstance(val, list):
        return val
    logger.warning(
        "catalog_pins.yaml at %s: expected list for %s, got %s; ignoring",
        path, key, type(val).__name__,
    )
    return []


def load_pins(
    path: Path,
    resource_type: str,
) -> tuple[set[tuple[str, str]], set[tuple[str, str]]]:
    """Return (pins, exclusions) for the given resource_type ('mcp' | 'skills').

    Robust against schema drift — malformed `pins:` / `exclusions:` (e.g. a
    dict or scalar instead of a list of entries) logs a warning and falls
    back to empty, rather than raising AttributeError downstream.
    """
    if not path.exists():
        return set(), set()
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except Exception:
        logger.warning("catalog_pins.yaml malformed at %s", path, exc_info=True)
        return set(), set()
    if not isinstance(data, dict):
        logger.warning(
            "catalog_pins.yaml at %s: top-level must be a mapping; ignoring",
            path,
        )
        return set(), set()
    section = data.get(resource_type)
    if not isinstance(section, dict):
        return set(), set()
    pins = _coerce_list(section.get("pins"), path, f"{resource_type}.pins")
    excl = _coerce_list(section.get("exclusions"), path, f"{resource_type}.exclusions")
    return pins_to_set(pins), pins_to_set(excl)
