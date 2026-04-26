"""Deployment event emitter.

Writes fine-grained timeline events into deployments.deployment_events.
Each event is immediately committed so a live SSE consumer can tail the
log without waiting on the orchestrator's long-running transaction.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

Level = Literal["info", "warn", "error", "success"]


class DeploymentEventEmitter:
    """Emits events for a single deployment into deployment_events.

    A new emitter is constructed per deployment/run. The emitter holds
    a reference to the orchestrator's SQLAlchemy session so the writes
    share the same connection pool; each emit is committed so readers
    see events immediately.
    """

    def __init__(self, session: AsyncSession, deployment_id: str):
        self._session = session
        self._deployment_id = deployment_id

    async def emit(
        self,
        step: str,
        message: str,
        *,
        substep: str | None = None,
        level: Level = "info",
        detail: dict[str, Any] | None = None,
    ) -> None:
        """Insert one event row and commit.

        Failures to emit are logged but never raised — an event-log
        hiccup must not break the deploy pipeline.
        """
        try:
            await self._session.execute(
                text(
                    "INSERT INTO deployments.deployment_events "
                    "(deployment_id, step, substep, level, message, detail) "
                    "VALUES (:did, :step, :sub, :level, :msg, CAST(:detail AS jsonb))"
                ),
                {
                    "did": self._deployment_id,
                    "step": step,
                    "sub": substep,
                    "level": level,
                    "msg": message,
                    "detail": json.dumps(detail or {}),
                },
            )
            await self._session.commit()
        except Exception:  # pragma: no cover — defensive only
            logger.warning(
                "Failed to emit deployment event step=%s substep=%s",
                step, substep, exc_info=True,
            )
            try:
                await self._session.rollback()
            except Exception:
                pass
