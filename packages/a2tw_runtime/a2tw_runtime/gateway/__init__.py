"""Gateway wiring for generated agent packages."""

from a2tw_runtime.gateway.tools import load_gateway_tools
from a2tw_runtime.gateway.identity import get_user_access_token

__all__ = ["load_gateway_tools", "get_user_access_token"]
