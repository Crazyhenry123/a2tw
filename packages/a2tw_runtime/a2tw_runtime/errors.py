"""Error hierarchy for generated agent packages.

The agent process catches these and turns them into user-visible
tool-call failure strings. Everything inherits from ``A2TWError`` so
a catch-all in the generated entry_point can distinguish SDK errors
from genuinely unexpected exceptions.
"""

from __future__ import annotations


class A2TWError(Exception):
    """Base for all a2tw_runtime errors."""


class GatewayBootstrapError(A2TWError):
    """load_gateway_tools failed to contact the gateway or parse its response."""


class GatewayInvocationError(A2TWError):
    """A gateway-backed tool returned an error at invocation time."""


class IdentityError(A2TWError):
    """The runtime couldn't resolve a per-user token."""


class A2TWToolError(A2TWError):
    """Raised by tool bodies to signal a recoverable skill/tool failure.

    The model sees the message; the agent keeps running.
    """
