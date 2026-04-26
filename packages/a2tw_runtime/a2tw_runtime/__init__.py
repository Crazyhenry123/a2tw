"""a2tw_runtime — runtime SDK for generated agent packages.

Imported at cold start by the generated ``src/entry_point.py``:

    from a2tw_runtime.skills import load_md_skills
    from a2tw_runtime.gateway import load_gateway_tools

The SDK owns three concerns that used to live inline in generated code:

  * **MD skill loading** (``skills.md_loader``) — enumerate
    ``skills/<slug>/SKILL.md`` files, parse frontmatter, and wrap each as
    a Strands ``@tool`` that reads the body on demand.

  * **Gateway tool bootstrap** (``gateway.tools``) — discover the
    per-department AgentCore Gateway via env var, call MCP
    ``tools/list``, filter by the agent's allowlist, and return
    Strands-compatible callables.

  * **Per-user identity** (``gateway.identity``) — thin wrapper over
    ``bedrock_agentcore.identity`` for skills that need a user token.

Version lock-in: the generated ``pyproject.toml`` pins a specific
a2tw-runtime version. Shipping a bug fix means bumping the version and
rebuilding packages; we never float. See Phase 7 (template pack
pinning at proposal sign time) for how this interacts with proposal
lifecycle.
"""

__version__ = "0.1.0"
