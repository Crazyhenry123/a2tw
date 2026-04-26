"""Shared fixtures for system_generator unit tests."""

import sys
from pathlib import Path

# Make ``app...`` imports resolve when running pytest from the repo root or
# from services/system_generator/.
_service_root = Path(__file__).resolve().parent.parent
if str(_service_root) not in sys.path:
    sys.path.insert(0, str(_service_root))
