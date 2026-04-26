"""Per-user identity helpers.

The agent runtime receives per-invocation identity via the
``WorkloadAccessToken`` header (see Phase 0 P.2). Tools that need a
user-scoped token (e.g. Salesforce skill on behalf of User X) pull it
from context here — not from env, not from AWS IMDS, and never from a
shared secret.

Phase 3 scope: helper only. Actual per-user OAuth flow (the
``@requires_access_token`` decorator from bedrock_agentcore) is
wired in by Phase 5 tool authoring, because that's where per-user
skills get composed.
"""

from __future__ import annotations

import logging
import os
from typing import Optional

from a2tw_runtime.errors import IdentityError

logger = logging.getLogger(__name__)


def get_user_access_token() -> Optional[str]:
    """Return the workload access token for the current invocation.

    Returns ``None`` if the runtime hasn't populated context (e.g. a
    local test run outside AgentCore). Raises ``IdentityError`` when
    the SDK IS available but fails to extract the token, OR when a
    production invocation (``AGENTCORE_SESSION_ID`` set) is missing
    the ``bedrock_agentcore`` package — that's a broken container
    image and must not silently degrade to anonymous behavior.
    """
    try:
        from bedrock_agentcore.runtime.context import BedrockAgentCoreContext  # type: ignore[import-not-found]
    except ImportError:
        # P3-4: fail loud in production (env says we're inside an
        # AgentCore invocation). Silent None would mask a broken
        # container until the first user-scoped tool call hours later.
        if os.environ.get("AGENTCORE_SESSION_ID"):
            raise IdentityError(
                "bedrock_agentcore not importable, but AGENTCORE_SESSION_ID "
                "is set. This indicates a broken container image — the SDK "
                "must ship with bedrock_agentcore in production."
            )
        logger.debug(
            "bedrock_agentcore not importable — no user token available "
            "(expected in local tests)"
        )
        return None

    try:
        token = BedrockAgentCoreContext.get_workload_access_token()
    except Exception as e:
        raise IdentityError(
            f"Failed to read workload access token from AgentCore "
            f"context: {e.__class__.__name__}"
        ) from e

    return token
