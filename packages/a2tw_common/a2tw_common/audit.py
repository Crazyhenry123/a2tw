"""Audit event logger — writes to governance.audit_events.

Usage in a router:
    audit = AuditLogger(session)
    await audit.log(user, "agent.create", "agent", agent_id, details={"name": body.name})

All writes are fire-and-forget: errors are logged but never raised so they
cannot break the primary operation.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

_INSERT = text(
    "INSERT INTO governance.audit_events"
    " (actor_id, actor_email, actor_role, action, resource_type,"
    "  resource_id, department, details)"
    " VALUES (:actor_id, :email, :role, :action, :rtype,"
    "  :rid, :dept, CAST(:details AS jsonb))"
)

# Audit details occasionally include JSONB columns that may hold secrets if a
# dept admin ignored warnings (lambda_env, source_config, vector_store_config,
# chunking_config). Redact by key name before persisting so anyone with
# audit-read access can't see plaintext secrets.
_REDACT_KEYS = {
    "lambda_env", "source_config", "vector_store_config",
    "chunking_config", "parsing_config",
    # Generic fallbacks
    "password", "secret", "token", "api_key",
}


def _redact(value: Any) -> Any:
    """Walk ``value`` and replace entries whose key (case-insensitive) is in
    ``_REDACT_KEYS`` with a placeholder. Strings/numbers pass through.
    """
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if isinstance(k, str) and k.lower() in _REDACT_KEYS:
                out[k] = "<redacted>"
            else:
                out[k] = _redact(v)
        return out
    if isinstance(value, list):
        return [_redact(v) for v in value]
    return value


class AuditLogger:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def log(
        self,
        user: dict,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        details: dict | None = None,
    ) -> None:
        """Insert an audit event. Fire-and-forget."""
        try:
            await self.session.execute(
                _INSERT,
                {
                    "actor_id": user.get("id"),
                    "email": user.get("email", ""),
                    "role": user.get("role_name", ""),
                    "action": action,
                    "rtype": resource_type,
                    "rid": resource_id or "",
                    "dept": user.get("department", ""),
                    "details": json.dumps(_redact(details or {})),
                },
            )
            await self.session.commit()
        except Exception:
            logger.warning("Failed to write audit event: %s", action, exc_info=True)
